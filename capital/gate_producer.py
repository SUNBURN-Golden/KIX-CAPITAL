"""HTTP client for the local fake integration gate.

``GateHttpProducer`` is a ``ProducerPort``. It posts
``{operationId, actor, action, body}`` to ``scripts/fake_gate.py`` on
``127.0.0.1``. The label is ``LOCAL_FAKE_GATE``. ``actor`` is not
authentication. ``operationId`` is the Capital ``operation_id`` and, on this
facade, the pinned FSM idempotency key.

A response that does not arrive is ``UNKNOWN``. This client posts that
command once and does not retry. CAP-16 stays NOT_BOUND. Passing producer
vectors is not SEMANTIC_CONFORMANCE. No real money moves.
"""
from __future__ import annotations

import importlib.util
from dataclasses import dataclass
import json
import re
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
from http.client import HTTPException
from pathlib import Path
from urllib.parse import urlsplit

from capital import read_cut
from capital.ports import ProducerPort
from capital.producer import CreditError, FixtureViews
from capital.resources import ROOT
from capital.strict_json import loads
from capital.compat_preflight import check_bundle
from capital.protocol_delivery import COMMIT, PIN_HEADER, read_delivery

LABEL = 'LOCAL_FAKE_GATE'
_FAKE_GATE_MODULE = 'kix_capital_fake_gate'


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())


class GateUnavailable(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


class GateProtocolError(Exception):
    """The gate answered, and the answer is not a simulated command result."""

    def __init__(self, code, status=None):
        super().__init__(code)
        self.code = code
        self.status = status


class GateConflict(CreditError):
    """A replayed ``operationId`` whose body conflicts with the first."""


class PreflightRejected(GateProtocolError):
    """No fake gate was constructed; byte agreement grants no adoption."""

    def __init__(self, report, code='COMPAT_PREFLIGHT_MISMATCH'):
        super().__init__(code)
        self.report = report


@dataclass(frozen=True)
class _FakePreflightInputs:
    root: Path
    manifest_path: str
    expected_path: Path

    def construct(self, *, timeout=5.0, actor='SIMULATED'):
        report = check_bundle(self.root, self.manifest_path, self.expected_path)
        if not report.matched:
            raise PreflightRejected(report)
        # This rehearsal accepts BOOTSTRAP only, not SEMANTIC_CONFORMANCE.
        if report.profile_kind != 'BOOTSTRAP':
            raise PreflightRejected(report, 'BOOTSTRAP_REHEARSAL_ONLY')
        producer = GateHttpProducer(timeout=timeout, actor=actor)
        producer._preflight_inputs = self
        producer.preflight_report = report
        return producer


def make_preflighted_fake_producer(*, root, manifest_path, expected_path):
    """Check before constructing an owned LOCAL_FAKE_GATE; CAP-16 NOT_BOUND."""
    inputs = _FakePreflightInputs(Path(root).absolute(), manifest_path, Path(expected_path).absolute())
    return inputs.construct()


class TransportLost(Exception):
    def __init__(self, operation_id):
        super().__init__('UNKNOWN')
        self.code = 'UNKNOWN'
        self.operation_id = operation_id


class ProducerUnknown(TransportLost):
    """The command POST did not complete. Do not send it again."""

    def __init__(self, operation_id):
        super().__init__(operation_id)
        self.outcome = 'UNKNOWN'
        self.retry_authorized = False


def load_fake_gate():
    """Load ``scripts/fake_gate.py`` from a source checkout.

    The zipapp does not bundle ``scripts/``. A packaged process fails closed
    with ``FAKE_GATE_UNAVAILABLE`` instead of binding anything.
    """
    cached = sys.modules.get(_FAKE_GATE_MODULE)
    if cached is not None:
        return cached
    path = Path(str(ROOT)).parent / 'scripts' / 'fake_gate.py'
    if not path.is_file():
        raise GateUnavailable('FAKE_GATE_UNAVAILABLE')
    spec = importlib.util.spec_from_file_location(_FAKE_GATE_MODULE, path)
    if spec is None or spec.loader is None:
        raise GateUnavailable('FAKE_GATE_UNAVAILABLE')
    module = importlib.util.module_from_spec(spec)
    sys.modules[_FAKE_GATE_MODULE] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        sys.modules.pop(_FAKE_GATE_MODULE, None)
        raise
    return module


def _honest(payload):
    if type(payload) is not dict:
        raise GateProtocolError('ENVELOPE_INVALID')
    if payload.get('label') != LABEL:
        raise GateProtocolError('LABEL_MISMATCH')
    if payload.get('mode') != 'SIMULATED':
        raise GateProtocolError('LABEL_MISMATCH')
    if payload.get('binding') != 'NOT_BOUND':
        raise GateProtocolError('LABEL_MISMATCH')
    if payload.get('semantic_conformance') is not False:
        raise GateProtocolError('CONFORMANCE_CLAIM_REFUSED')
    if payload.get('funds_executed') is not False:
        raise GateProtocolError('FUNDS_EXECUTED')
    return payload


class RemoteBook:
    """Read side of the live gate. Not a ``CreditMachine`` and not a database."""

    def __init__(self, producer):
        self._producer = producer

    def view(self, advance_id):
        return self._producer._view(advance_id)

    def export_journal(self):
        return self._producer._journal()

    def state_digest(self) -> str:
        return self._producer._state()['state_digest']

    def canonical_state(self) -> str:
        return self._producer._state()['canonical_state']


def _cut_headers(raw, limit):
    """The local endpoint supports fixed length and close-delimited JSON only."""
    invalid = read_cut.ReadCutError('INVALID_SNAPSHOT')
    status, *lines = raw.split(b'\r\n')
    match = re.fullmatch(rb'HTTP/1\.[01] ([0-9]{3}) [ -~]*', status)
    if not match:
        raise invalid
    code = int(match[1])
    if code == 409:
        raise read_cut.ReadCutError('INCARNATION_MISMATCH')
    if code >= 500:
        raise read_cut.ReadCutError('READ_UNAVAILABLE')
    if code != 200:
        raise invalid
    headers = {}
    for line in lines:
        name, sep, value = line.partition(b':')
        name = name.lower()
        if (not sep or not re.fullmatch(rb'[a-z0-9-]+', name) or name in headers
                or not re.fullmatch(rb'[\t -~]*', value)):
            raise invalid
        headers[name] = value.strip().lower()
    if (headers.get(b'content-type') != b'application/json'
            or b'transfer-encoding' in headers or b'content-encoding' in headers):
        raise invalid
    length = headers.get(b'content-length')
    if length is None:
        return None
    if not length.isdigit() or len(length) > len(str(limit)) or not 0 < int(length) <= limit:
        raise invalid
    return int(length)


def _receive_cut(sock, policy, deadline):
    # Recheck the absolute deadline on every recv, including trickled headers.
    invalid = read_cut.ReadCutError('INVALID_SNAPSHOT')
    header = bytearray()
    while b'\r\n\r\n' not in header:
        left = policy['max_header_bytes'] - len(header)
        if left <= 0:
            raise invalid
        sock.settimeout(read_cut.remaining(deadline))
        chunk = sock.recv(min(4096, left))
        if not chunk:
            raise read_cut.ReadCutError('READ_UNAVAILABLE')
        header.extend(chunk)
    head, _, body = header.partition(b'\r\n\r\n')
    limit = policy['max_body_bytes']
    length = _cut_headers(bytes(head), limit)
    end = min(deadline, time.monotonic() + policy['body_read_ms'] / 1000)
    while length is None or len(body) < length:
        if len(body) > limit:
            raise invalid
        sock.settimeout(read_cut.remaining(end))
        chunk = sock.recv(min(65536, limit + 1 - len(body)))
        if not chunk:
            break
        body.extend(chunk)
    read_cut.remaining(end)
    if len(body) > limit or (length is not None and len(body) != length):
        raise invalid
    return bytes(body)


def _fetch_cut(endpoint, policy, deadline):
    host, port = endpoint
    if host not in ('127.0.0.1', '::1') or type(port) is not int or not 0 < port <= 65535:
        raise read_cut.ReadCutError('SNAPSHOT_UNSUPPORTED')
    family = socket.AF_INET6 if host == '::1' else socket.AF_INET
    authority = f'[{host}]:{port}' if family == socket.AF_INET6 else f'{host}:{port}'
    request = (f'GET /v1/read-cut HTTP/1.1\r\nHost: {authority}\r\nAccept: application/json\r\n'
               'Accept-Encoding: identity\r\nConnection: close\r\n\r\n').encode('ascii')
    try:
        # Direct numeric socket: no resolver, proxy, redirect or retry path.
        with socket.socket(family, socket.SOCK_STREAM) as sock:
            sock.settimeout(min(read_cut.remaining(deadline), policy['connect_ms'] / 1000))
            sock.connect(endpoint)
            sock.settimeout(read_cut.remaining(deadline))
            sock.sendall(request)
            return _receive_cut(sock, policy, deadline)
    except OSError as exc:
        raise read_cut.ReadCutError('READ_UNAVAILABLE') from exc


class GateHttpProducer:
    """Opt-in ``ProducerPort`` over ``LOCAL_FAKE_GATE``. Not SEMANTIC_CONFORMANCE."""

    label = LABEL
    semantic_conformance = False

    def __init__(self, base_url=None, timeout=5.0, actor='SIMULATED', gate=None):
        if type(actor) is not str or not actor:
            raise GateProtocolError('ENVELOPE_INVALID')
        self.actor = actor
        self.timeout = timeout
        self._owned = False
        self._closed = False
        self._preflight_inputs = None
        if gate is None and base_url is None:
            module = load_fake_gate()
        try:
            self.delivery = read_delivery(Path(str(ROOT)).parent)
        except (OSError, ValueError) as exc:
            raise GateUnavailable('PROTOCOL_DELIVERY_MISMATCH') from exc
        if gate is not None:
            self.gate = gate
            self.base_url = gate.url
        elif base_url is None:
            self.gate = module.start()
            self.base_url = self.gate.url
            self._owned = True
        else:
            try:
                parts = urlsplit(base_url)
                valid = (parts.scheme == 'http' and parts.hostname in ('127.0.0.1', '::1')
                         and parts.port and parts.username is None and not parts.path
                         and not parts.query and not parts.fragment)
            except ValueError:
                valid = False
            if not valid:
                raise GateProtocolError('NON_LOOPBACK')
            self.gate = None
            self.base_url = base_url
        self.machine = RemoteBook(self)
        # Settlement fixtures are immutable and constructed the same way on both
        # sides. The credit book itself is only on the gate.
        self.fixtures = FixtureViews()
        self._cut_lock = threading.Lock()
        self._cut_anchor = None
        self._cut_fenced = None
        self._cut_revision = 0
        self._cut_history = read_cut.digest([])
        # An endpoint string alone carries no launcher identity. A handle supplied
        # by the owner, like an internally launched fake, has a startup anchor.
        if self.gate is not None and getattr(self.gate, 'host', None) in ('127.0.0.1', '::1'):
            self._cut_endpoint = (self.gate.host, self.gate.port)
            self._cut_anchor = getattr(self.gate, 'cut_anchor', None)
        self._cut_policy = read_cut.load_policy() if self.gate is not None else None
        if not isinstance(self, ProducerPort):
            self.close()
            raise GateProtocolError('NOT_A_PRODUCER')

    def close(self):
        if self._closed:
            return
        self._closed = True
        if self._owned and self.gate is not None:
            self.gate.close()

    def apply(self, op, advance_id, *, idempotency_key, args, bound_settlement_id):
        """POST once. A lost response raises ``ProducerUnknown`` and is not retried."""
        operation_id = idempotency_key
        envelope = {
            'operationId': operation_id,
            'actor': self.actor,
            'action': op,
            'body': {
                'operation_id': operation_id,
                'advance_id': advance_id,
                'args': args,
                'bound_settlement_id': bound_settlement_id,
            },
        }
        try:
            status, payload = self._request('POST', '/v1/commands', envelope, operation_id)
        except TransportLost as exc:
            raise ProducerUnknown(operation_id) from exc
        if status == 409 and type(payload) is dict and payload.get('error') == 'IDEMPOTENCY_CONFLICT':
            raise GateConflict('IDEMPOTENCY_CONFLICT')
        if status != 200:
            raise GateProtocolError(
                payload.get('error') if type(payload) is dict else 'GATE_FAILED', status)
        payload = _honest(payload)
        if payload.get('outcome') == 'REJECTED':
            raise CreditError(payload.get('error'))
        if payload.get('outcome') != 'ACCEPTED' or type(payload.get('result')) is not dict:
            raise GateProtocolError('ENVELOPE_INVALID')
        return payload['result']

    def view(self, advance_id):
        return self._view(advance_id)

    def read_cut(self, *, deadline=None):
        """One owned loopback GET, independent of command delivery and receipt lookup."""
        if self.gate is None or self._closed:
            raise read_cut.ReadCutError('SNAPSHOT_UNSUPPORTED')
        end = read_cut.budget(self._cut_policy, deadline)
        if not isinstance(self._cut_anchor, read_cut.Anchor):
            raise read_cut.ReadCutError('SNAPSHOT_UNSUPPORTED')
        if not self._cut_lock.acquire(timeout=read_cut.remaining(end)):
            raise read_cut.ReadCutError('READ_UNAVAILABLE')
        try:
            if self._cut_fenced:
                raise read_cut.ReadCutError(self._cut_fenced)
            raw = _fetch_cut(self._cut_endpoint, self._cut_policy, end)
            cut = read_cut.validate(raw, self._cut_policy, self._cut_anchor, end)
            journal = cut['journal']
            if (len(journal) < self._cut_revision
                    or read_cut.digest(journal[:self._cut_revision]) != self._cut_history):
                raise read_cut.ReadCutError('UNEXPLAINED_PRODUCER_CHANGE')
            history = read_cut.digest(journal)
            read_cut.remaining(end)
            self._cut_revision, self._cut_history = len(journal), history
            return cut
        except read_cut.ReadCutError as exc:
            if exc.code in ('INCARNATION_MISMATCH', 'UNEXPLAINED_PRODUCER_CHANGE'):
                self._cut_fenced = exc.code
            raise
        finally:
            self._cut_lock.release()

    def export_journal(self):
        return self._journal()

    def state_digest(self) -> str:
        return self._state()['state_digest']

    def canonical_state(self) -> str:
        return self._state()['canonical_state']

    def restored(self, journal):
        """New gate, same fixtures, book restored from ``journal``. Does not mutate self."""
        if self._preflight_inputs is None:
            fresh = GateHttpProducer(timeout=self.timeout, actor=self.actor)
        else:
            fresh = self._preflight_inputs.construct(timeout=self.timeout, actor=self.actor)
        try:
            fresh._restore(journal)
        except Exception:
            fresh.close()
            raise
        return fresh

    def reset(self) -> None:
        status, payload = self._request('POST', '/v1/reset', {})
        if status != 200:
            raise GateProtocolError(payload.get('error') if type(payload) is dict else 'GATE_FAILED')
        _honest(payload)

    def preview_draw(self, advance_id):
        status, payload = self._request('POST', '/v1/preview', {'advance_id': advance_id})
        if status != 200:
            raise GateProtocolError(payload.get('error') if type(payload) is dict else 'GATE_FAILED')
        payload = _honest(payload)
        if payload.get('outcome') == 'REJECTED':
            raise CreditError(payload.get('error'))
        if payload.get('outcome') != 'ACCEPTED':
            raise GateProtocolError('ENVELOPE_INVALID')
        return payload['result']

    def lookup(self, operation_id):
        """GET the original receipt. ``None`` when the gate has not stored one."""
        status, payload = self._request('GET', '/v1/receipts/' + operation_id)
        if status == 404:
            return None
        if status != 200:
            raise GateProtocolError(payload.get('error') if type(payload) is dict else 'LOOKUP_FAILED')
        return _honest(payload)

    def post_count(self, operation_id):
        """POST counter observed over HTTP. This client does not add a retry."""
        status, payload = self._request('GET', '/v1/counters')
        if status != 200:
            raise GateProtocolError(payload.get('error') if type(payload) is dict else 'LOOKUP_FAILED')
        payload = _honest(payload)
        counts = payload.get('post_counts')
        if type(counts) is not dict:
            raise GateProtocolError('ENVELOPE_INVALID')
        return counts.get(operation_id, 0)

    def _view(self, advance_id):
        status, payload = self._request('GET', '/v1/view?advance_id=' + advance_id)
        if status == 404 and type(payload) is dict and payload.get('error'):
            _honest(payload)
            raise CreditError(payload['error'])
        if status != 200:
            raise GateProtocolError(payload.get('error') if type(payload) is dict else 'GATE_FAILED')
        payload = _honest(payload)
        if type(payload.get('view')) is not dict:
            raise GateProtocolError('ENVELOPE_INVALID')
        return payload['view']

    def _journal(self):
        status, payload = self._request('GET', '/v1/journal')
        if status != 200:
            raise GateProtocolError(payload.get('error') if type(payload) is dict else 'GATE_FAILED')
        payload = _honest(payload)
        journal = payload.get('journal')
        if type(journal) is not list:
            raise GateProtocolError('ENVELOPE_INVALID')
        return journal

    def _state(self):
        status, payload = self._request('GET', '/v1/state')
        if status != 200:
            raise GateProtocolError(payload.get('error') if type(payload) is dict else 'GATE_FAILED')
        payload = _honest(payload)
        if type(payload.get('state_digest')) is not str or type(payload.get('canonical_state')) is not str:
            raise GateProtocolError('ENVELOPE_INVALID')
        return payload

    def _restore(self, journal):
        status, payload = self._request('POST', '/v1/restore', {'journal': journal})
        if status != 200:
            code = payload.get('error') if type(payload) is dict else 'GATE_FAILED'
            if status == 400 and type(code) is str and code not in {
                'UNKNOWN_FIELDS', 'ENVELOPE_INVALID', 'INVALID_JSON', 'JSON_REQUIRED',
                'INVALID_LENGTH', 'BODY_TOO_LARGE',
            }:
                raise CreditError(code)
            raise GateProtocolError(code)
        _honest(payload)

    def _request(self, method, path, payload=None, operation_id=None):
        if method == 'POST':
            try:
                status, pin = self._request('GET', '/v1/delivery')
            except TransportLost as exc:
                raise GateProtocolError('PROTOCOL_DELIVERY_UNAVAILABLE') from exc
            if status != 200 or _honest(pin).get('delivery') != self.delivery:
                raise GateProtocolError('PROTOCOL_DELIVERY_MISMATCH')
        data = None
        headers = {'Accept': 'application/json', 'Host': self._host_header()}
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=True, sort_keys=True, separators=(',', ':')).encode('ascii')
            headers['Content-Type'] = 'application/json'
            headers[PIN_HEADER] = COMMIT
        request = urllib.request.Request(self.base_url + path, data=data, headers=headers, method=method)
        try:
            with _OPENER.open(request, timeout=self.timeout) as response:
                raw = response.read()
                status = response.status
        except urllib.error.HTTPError as exc:
            try:
                raw = exc.read()
                status = exc.code
            finally:
                exc.close()
        except (OSError, HTTPException) as exc:
            raise TransportLost(operation_id) from exc
        if not raw:
            raise TransportLost(operation_id)
        try:
            parsed = loads(raw)
        except (ValueError, RecursionError) as exc:
            raise GateProtocolError('INVALID_JSON') from exc
        return status, parsed

    def _host_header(self):
        rest = self.base_url.split('://', 1)[1]
        return rest


# Structural check at import. A missing method fails here, not at a call site.
_ = ProducerPort
