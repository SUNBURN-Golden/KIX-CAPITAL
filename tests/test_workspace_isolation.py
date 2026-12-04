"""Two loopback services sharing one interpreter and synthetic identifiers."""

from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from http.client import HTTPConnection
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from urllib.parse import urlencode

from capital.agent_lane import ACTIVE_GENERATION, ACTIVE_GRANT_ID
from capital.keyset import DEV_KEYSET_ALG, DEV_KEYSET_FORMAT, DEV_KEYSET_NAME, build_signer, load_dev_keyset
from capital.server import make_server
from capital.service import digest
from capital.store import FILE_NAME, verify_document
from capital.verify import verify_manifest


CASE = 'sim-shared'
FIXTURE = 'sim-committed'
PROPOSAL = 'sim-shared-proposal'
EVENT_LOG = 'events.jsonl'
COMMANDS = '/api/commands'
PROPOSE = '/api/agent/propose_action'
GRANT = {'grant_id': ACTIVE_GRANT_ID, 'generation': ACTIVE_GENERATION, 'now': 10}


@dataclass(frozen=True)
class Session:
    port: int
    instance: str
    token: str = field(repr=False)


def request(port, method, path, *, token=None, body=None):
    headers = {} if token is None else {'X-Capital-Token': token}
    if body is not None:
        headers['Content-Type'] = 'application/json'
        body = json.dumps(body)
    with closing(HTTPConnection('127.0.0.1', port, timeout=5)) as client:
        client.request(method, path, body=body, headers=headers)
        with client.getresponse() as response:
            return response.status, response.read()


def command_identity(operation_id, op, advance_id=CASE, **args):
    return {'operation_id': operation_id, 'op': op, 'advance_id': advance_id, 'args': args}


def receipt_path(operation_id, instance):
    return f'/api/operations/{operation_id}?' + urlencode({'instance_id': instance})


class WorkspaceIsolationTests(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.directories = {name: Path(scratch.name) / name for name in ('A', 'B')}
        for directory in self.directories.values():
            directory.mkdir()
        self.tokens = []
        self.keys = {}
        self.manifests = []

    @contextmanager
    def serve(self, name, *, persisted=False):
        directory = self.directories[name]
        server = make_server(
            0, workspace=directory if persisted else None,
            signer=build_signer(directory, dev_keyset=True) if persisted else None,
            event_log=directory / EVENT_LOG,
        )
        # Join the HTTP request workers as well as the serve_forever thread.
        server.daemon_threads = False
        worker = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.01})
        try:
            worker.start()
            state = self.json_reply(request(server.server_port, 'GET', '/api/state'))
            self.assertEqual(state['auth']['role'], 'organizer')
            self.assertEqual(state['auth']['authentication'], 'NOT_BOUND')
            self.assertEqual(state['workspace']['kind'], 'LOCAL_FILE_WORKSPACE' if persisted else 'MEMORY')
            self.assertEqual(state['workspace']['status'], 'ACTIVE')
            yield Session(server.server_port, state['instance_id'], self.record_token(state))
        finally:
            if worker.ident is not None:
                server.shutdown()
            server.server_close()
            if worker.ident is not None:
                worker.join(timeout=5)
                self.assertFalse(worker.is_alive(), f'{name} server did not stop')

    def record_token(self, response):
        token = response['local_token']
        self.assertTrue(isinstance(token, str) and token, 'Expected a local session token')
        self.assertFalse(token in self.tokens, 'A role or service reused a local session token')
        self.tokens.append(token)
        return token

    def json_reply(self, response):
        status, raw = response
        self.assertEqual(status, 200)
        return json.loads(raw)

    def get(self, session, path):
        return self.json_reply(request(session.port, 'GET', path, token=session.token))

    def post(self, session, path, body):
        return self.json_reply(request(session.port, 'POST', path, token=session.token, body=body))

    def seed_histories(self, a, b):
        self.assertNotEqual(a.instance, b.instance)
        receipts = {'A': {}, 'B': {}}
        for name, session, identity in (
            ('A', a, command_identity('shared-offer', 'offer', fixture_id=FIXTURE, amount=100)),
            ('B', b, command_identity('shared-offer', 'offer', fixture_id=FIXTURE, amount=200)),
            ('A', a, command_identity('shared-step', 'approve')),
            ('B', b, command_identity('shared-step', 'reject')),
            ('A', a, command_identity('a-only', 'bind_settlement')),
        ):
            with self.subTest(workspace=name, operation=identity['operation_id']):
                receipt = self.post(session, COMMANDS, {**identity, 'instance_id': session.instance})
                self.assertEqual(receipt['outcome'], 'ACCEPTED')
                self.assertEqual(receipt['operation_id'], identity['operation_id'])
                self.assertEqual(receipt['instance_id'], session.instance)
                self.assertIs(receipt['transport_duplicate'], False)
                self.assertIs(receipt['funds_executed'], False)
                receipts[name][identity['operation_id']] = {'fingerprint': digest(identity), 'receipt': receipt}

        histories = {}
        for name, session, amount, phase, ops in (
            ('A', a, 100, 'APPROVED', [('shared-offer', 'offer'), ('shared-step', 'approve'),
                                    ('a-only', 'bind_settlement')]),
            ('B', b, 200, 'REJECTED', [('shared-offer', 'offer'), ('shared-step', 'reject')]),
        ):
            with self.subTest(workspace=name):
                history = self.live_history(session, receipts[name])
                case, = history['cases']
                self.assertEqual((case['advance_id'], case['amount'], case['phase']), (CASE, amount, phase))
                self.assertEqual(
                    [(row['idempotency_key'], row['op'], row['advance_id']) for row in history['journal']],
                    [(operation_id, op, CASE) for operation_id, op in ops],
                )
                self.assertEqual(history['journal'][0]['body']['amount'], amount)
                for operation_id, op in ops:
                    result = receipts[name][operation_id]['receipt']['result']
                    self.assertEqual(result['applied'], op)
                    self.assertEqual(result['credit']['amount'], amount)
                    self.assertEqual(result['credit']['phase'], 'OFFERED' if op == 'offer' else phase)
                histories[name] = history
        self.assertNotEqual(histories['A']['state_digest'], histories['B']['state_digest'])
        return histories, receipts

    def live_history(self, session, receipts):
        state = self.get(session, '/api/state')
        self.assertEqual(state['instance_id'], session.instance)
        self.assertTrue(state['local_token'] == session.token, 'Organizer session token changed')
        self.assertEqual(state['operation_count'], len(receipts))
        export = self.get(session, '/api/export')
        self.assertEqual(export['instance_id'], session.instance)
        self.assertIs(export['replay_matched'], True)
        self.assertEqual(export['state_digest'], state['state_digest'])
        for operation_id, stored in receipts.items():
            with self.subTest(operation=operation_id):
                self.assertEqual(self.get(session, receipt_path(operation_id, session.instance)), stored['receipt'])
        return {key: state[key] for key in ('cases', 'state_digest', 'operation_count')} | {'journal': export['journal']}

    def assert_refused(self, target, other):
        identity = command_identity('boundary-probe', 'offer', 'sim-boundary-probe', fixture_id=FIXTURE, amount=100)
        for token, instance, status, error in (
            (other.token, target.instance, 403, 'LOCAL_TOKEN_REQUIRED'),
            (target.token, other.instance, 409, 'SESSION_CHANGED'),
        ):
            with self.subTest(error=error):
                for method, path, body in (
                    ('POST', COMMANDS, {**identity, 'instance_id': instance}),
                    ('GET', receipt_path('shared-offer', instance), None),
                ):
                    got_status, raw = request(target.port, method, path, token=token, body=body)
                    self.assertEqual((got_status, json.loads(raw)), (status, {'error': error}), method)

    def assert_peer_operations(self, a, b, receipts):
        for name, target, peer, own_amount, peer_amount in (
            ('A', a, b, 100, 200), ('B', b, a, 200, 100),
        ):
            with self.subTest(workspace=name):
                self.assert_refused(target, peer)
                offer = command_identity('shared-offer', 'offer', fixture_id=FIXTURE, amount=own_amount)
                body = {**offer, 'instance_id': target.instance}
                replay = self.post(target, COMMANDS, body)
                self.assertEqual(replay, {**receipts[name]['shared-offer']['receipt'], 'transport_duplicate': True})
                body['args']['amount'] = peer_amount
                status, raw = request(target.port, 'POST', COMMANDS, token=target.token, body=body)
                self.assertEqual((status, json.loads(raw)), (409, {'error': 'IDEMPOTENCY_CONFLICT'}))
        self.assertEqual(self.get(b, receipt_path('a-only', b.instance)), {
            'outcome': 'UNKNOWN', 'operation_id': 'a-only', 'instance_id': b.instance,
            'retry_authorized': False,
        })

    def collide_proposals(self, a, b):
        agents = []
        for organizer, amount in ((a, 100), (b, 200)):
            bound = self.post(organizer, '/api/session', {'role': 'agent'})
            self.assertEqual(bound['role'], 'agent')
            agent = Session(organizer.port, organizer.instance, self.record_token(bound))
            body = {**GRANT, 'proposal_id': PROPOSAL, 'surface': 'capital:offer', 'kind': 'PROPOSE', 'amount': amount}
            first = self.post(agent, PROPOSE, body)
            self.assertIs(first['duplicate'], False)
            self.assertEqual(first['proposal']['proposal_id'], PROPOSAL)
            self.assertEqual(first['proposal']['phase'], 'HUMAN_PENDING')
            self.assertEqual(first['proposal']['amount'], amount)
            self.assertIs(first['proposal']['effects_executed'], False)
            agents.append((agent, body, first))
        withdrawn = self.post(agents[0][0], '/api/agent/withdraw_proposal', {**GRANT, 'proposal_id': PROPOSAL})
        self.assertEqual(withdrawn['proposal']['phase'], 'WITHDRAWN')
        self.assert_proposal_replay(*agents[1])
        return agents[1]

    def assert_proposal_replay(self, agent, body, original):
        self.assertEqual(self.post(agent, PROPOSE, body), {**original, 'duplicate': True})

    def write_keysets(self):
        for name, directory in self.directories.items():
            key = f'DEV_ONLY_workspace_{name}'.encode('ascii').ljust(32, b'.')
            self.keys[name] = key
            document = {
                'format': DEV_KEYSET_FORMAT, 'label': 'DEV_ONLY', 'active_kid': 'kid-1',
                'keys': [{'kid': 'kid-1', 'alg': DEV_KEYSET_ALG, 'status': 'ACTIVE', 'key_hex': key.hex()}],
            }
            fd = os.open(directory / DEV_KEYSET_NAME, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, 'w', encoding='utf-8') as output:
                os.fchmod(output.fileno(), 0o600)
                json.dump(document, output)

    def checked_workspace(self, name, session, history, receipts):
        path = self.directories[name] / FILE_NAME
        raw = path.read_bytes()
        self.assert_no_material(raw, f'{name}/{FILE_NAME}')
        envelope = verify_document(json.loads(raw))
        self.assertEqual(envelope['saved_by_instance'], session.instance)
        self.assertEqual(envelope['payload'], {
            'journal': history['journal'], 'receipts': receipts,
            'case_fixtures': {CASE: FIXTURE}, 'state_digest': history['state_digest'],
        })
        return raw

    def assert_manifests(self, a, b, histories, receipts):
        keysets = {name: load_dev_keyset(directory / DEV_KEYSET_NAME) for name, directory in self.directories.items()}
        for name, session in (('A', a), ('B', b)):
            surface = f'{name} manifest ({session.instance})'
            status, raw = request(session.port, 'GET', '/api/export/manifest', token=session.token)
            self.assert_no_material(raw, surface)
            self.manifests.append((surface, raw))
            manifest = self.json_reply((status, raw))
            self.assertEqual(manifest['instance_id'], session.instance)
            self.assertEqual(manifest['label'], 'SIMULATED')
            self.assertEqual(manifest['signature']['kid'], 'kid-1')
            self.assertEqual(manifest['signature']['alg'], DEV_KEYSET_ALG)
            self.assertEqual(manifest['signature']['label'], 'DEV_ONLY')
            self.assertEqual(manifest['sections']['journal']['body']['entries'], histories[name]['journal'])
            self.assertEqual(manifest['sections']['receipts']['body']['receipts'], receipts[name])
            self.assertEqual(manifest['sections']['fixtures']['body']['label'], 'READ_ONLY_FIXTURE')
            for signer, keyset in keysets.items():
                with self.subTest(manifest=name, keyset=signer):
                    report = verify_manifest(manifest, keyset=keyset)
                    if signer == name:
                        self.assertIs(report['ok'], True)
                        self.assertEqual(report['signature'], 'VERIFIED_DEV_ONLY_INTEGRITY')
                    else:
                        self.assertIs(report['ok'], False)
                        self.assertEqual(report['reason'], 'SIGNATURE_MISMATCH')
                        self.assertEqual(report['signature'], 'SIGNATURE_MISMATCH')
                    for document in (manifest, report):
                        self.assertEqual(document['authentication'], 'NOT_BOUND')
                        self.assertIs(document['stage7_authenticated_export'], False)

    def assert_no_material(self, raw, surface, *, keyset_owner=None):
        for token in self.tokens:
            self.assertFalse(token.encode('ascii') in raw, f'{surface} contains a session token')
        for name, key in self.keys.items():
            if name != keyset_owner:
                self.assertFalse(key in raw or key.hex().encode('ascii') in raw,
                                 f'{surface} contains {name} key material')

    def assert_recorded_surfaces(self, receipts):
        for name, directory in self.directories.items():
            for path in directory.iterdir():
                owner = name if path.name == DEV_KEYSET_NAME else None
                self.assert_no_material(path.read_bytes(), f'{name}/{path.name}', keyset_owner=owner)
            rows = [json.loads(line) for line in (directory / EVENT_LOG).read_bytes().splitlines()]
            successful = {row['operation_id'] for row in rows if row['route'] == COMMANDS and row['status'] == 200}
            self.assertEqual(successful, set(receipts[name]), f'{name} successful command events')
        for surface, raw in self.manifests:
            self.assert_no_material(raw, surface)

    def assert_unchanged(self, name, session, histories, receipts, saved=None):
        self.assertEqual(self.live_history(session, receipts[name]), histories[name], name)
        if saved is not None:
            path = self.directories[name] / FILE_NAME
            self.assertTrue(path.read_bytes() == saved[name], f'{name}/{FILE_NAME} changed')

    def test_in_memory_services_isolate_colliding_identifiers(self):
        with self.serve('A') as a, self.serve('B') as b:
            histories, receipts = self.seed_histories(a, b)
            self.assert_peer_operations(a, b, receipts)
            self.collide_proposals(a, b)
            self.assert_unchanged('A', a, histories, receipts)
            self.assert_unchanged('B', b, histories, receipts)
        self.assert_recorded_surfaces(receipts)

    def test_file_workspaces_isolate_results_across_one_restart(self):
        self.write_keysets()
        with self.serve('B', persisted=True) as b:
            with self.serve('A', persisted=True) as a:
                histories, receipts = self.seed_histories(a, b)
                saved = {name: self.checked_workspace(name, session, histories[name], receipts[name])
                         for name, session in (('A', a), ('B', b))}
                self.assert_peer_operations(a, b, receipts)
                b_proposal = self.collide_proposals(a, b)
                self.assert_manifests(a, b, histories, receipts)
                self.assert_unchanged('A', a, histories, receipts, saved)
                self.assert_unchanged('B', b, histories, receipts, saved)

            self.assert_unchanged('B', b, histories, receipts, saved)
            with self.serve('A', persisted=True) as restarted:
                self.assertNotIn(restarted.instance, (a.instance, b.instance))
                self.assert_refused(restarted, a)
                self.assert_manifests(restarted, b, histories, receipts)
                self.assert_proposal_replay(*b_proposal)
                self.assert_unchanged('A', restarted, histories, receipts, saved)
                self.assert_unchanged('B', b, histories, receipts, saved)
        self.assert_recorded_surfaces(receipts)
