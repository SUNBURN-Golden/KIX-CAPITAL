const $ = id => document.getElementById(id);
const storageKey = 'kix-capital-pending-v1';
let state, selected, pending, repaymentDraftKey, sessionToken = null, busy = true, storageBlocked = false;
const number = value => new Intl.NumberFormat('ko-KR').format(value);
const phaseNames = {OFFERED:'제안됨',APPROVED:'모의 승인',DRAWN:'노출 기록',CLOSED:'종결',DEFAULTED:'미이행 메모',REJECTED:'거절',CANCELLED:'취소'};
const actionNames = {approve:'모의 승인',reject:'모의 거절',cancel:'제안 취소',bind_settlement:'정산 근거 연결',draw:'모의 노출 기록',close:'노출 종결',default:'미이행 메모',reconcile:'저널 재생 검증'};
const errors = {SETTLEMENT_NOT_COMMITTED:'정산 근거가 COMMITTED가 아니므로 노출 기록을 보류했습니다.',ADVANCE_EXCEEDS_OPEN_FACE:'공유 청구의 미예약 액면을 초과했습니다.',REFUND_OBLIGATION_OPEN:'환불 부담이 미정인 청구는 제안할 수 없습니다.',REPAYMENT_EXCEEDS_OUTSTANDING:'남은 모의 노출보다 큰 금액입니다.',OUTSTANDING_REMAINS:'노출이 남아 있습니다. 상환 메모 후 종결할 수 있습니다.',REPAYMENT_ORDER:'다른 화면에서 상태가 변경되었습니다. 현재 순번을 확인하세요.',ROLE_FORBIDDEN:'이 합성 역할은 해당 작업을 할 수 없습니다.',ROLE_UNKNOWN:'알 수 없는 합성 역할입니다.',ROLE_MISMATCH:'요청 역할이 루프백 토큰에 묶인 역할과 다릅니다.',SESSION_REQUIRED:'이 합성 역할은 세션 토큰에 묶여 있지 않습니다.',SIM_CLOCK_STALE:'sim_day가 다른 곳에서 바뀌었습니다. 새로고침해 현재 sim_day를 확인하세요.',SIM_CLOCK_NOT_ADVANCING:'sim_day는 되돌리거나 같은 값으로 둘 수 없습니다.',SIM_CLOCK_STEP:'한 번에 진행할 수 있는 일수를 넘었습니다.',SIMULATION_CAPACITY:'시뮬레이션 용량 한도에 도달했습니다.'};
const syntheticRoles = ['organizer','auditor','observer'];
const roleStorageKey = 'kix-capital-role';
function currentRole(){const value=$('role')?.value;return syntheticRoles.includes(value)?value:'organizer';}
function rememberRole(value){try{sessionStorage.setItem(roleStorageKey,value);}catch{}}
function can(permission){return !!state?.auth?.permissions?.[permission]?.allowed;}
function permissionReason(permission){return state?.auth?.permissions?.[permission]?.reason||`${currentRole()} 역할은 ${permission} 권한이 없습니다.`;}
function notice(text, error=false) { $('notice').textContent=text; $('notice').classList.toggle('error',error); }
function readPending(){
 try{
  const value=localStorage.getItem(storageKey);
  if(value===null){pending=null;return;}
  const saved=JSON.parse(value);
  if(!['operation_id','instance_id','op'].every(key=>typeof saved?.[key]==='string'&&saved[key].length))throw Error();
  pending=saved;
 }catch{storageBlocked=true;pending=null;}
}
function savePending(value){try{if(value)localStorage.setItem(storageKey,JSON.stringify(value));else localStorage.removeItem(storageKey);pending=value;}catch{storageBlocked=true;throw Error('STORAGE_UNAVAILABLE');}}
function applyRoleGate(el, permission, blocked){
 if(!state?.auth?.permissions){el.disabled=blocked;return;}
 const decision=state.auth.permissions[permission];
 const allowed=!!decision?.allowed;
 if(el.dataset.roleDescribed===undefined)el.dataset.roleDescribed=el.getAttribute('aria-describedby')??'';
 if(!allowed){el.disabled=true;el.title=decision?.reason||permissionReason(permission);el.setAttribute('aria-describedby','role-reason');return;}
 el.disabled=blocked;
 if(!blocked){el.removeAttribute('title');const prior=el.dataset.roleDescribed;if(prior)el.setAttribute('aria-describedby',prior);else el.removeAttribute('aria-describedby');}
}
function renderRoleBar(){
 const auth=state?.auth;
 if(!auth){$('role-status').textContent='identity NOT_BOUND';return;}
 $('role-status').textContent=`${auth.role} · identity ${auth.identity}`;
 const denied=Object.entries(auth.permissions).filter(([,item])=>!item.allowed);
 $('role-reason').textContent=denied.length?`${auth.role} 역할 경계: ${denied[0][1].reason}`:`${auth.role} 합성 역할로 로컬 명령을 진행할 수 있습니다. 실명 신원은 NOT_BOUND입니다.`;
}
function fileWorkspaceActive(){return !!(state&&state.workspace&&state.workspace.kind==='LOCAL_FILE_WORKSPACE'&&state.workspace.status==='ACTIVE');}
function writesBlocked(){return storageBlocked||!!(state&&state.workspace&&state.workspace.status!=='ACTIVE');}
function receiptLookup(op){
 const overlay=['advance_day','post_recovery','post_writeoff','post_repayment','extend_maturity'].includes(op);
 return {overlay,permission:overlay?'projection:read':'receipt:read'};
}
function recoveryFence(){
 const changed=!!(pending&&state&&pending.instance_id!==state.instance_id);
 const needsLookup=['post_repayment','extend_maturity'].includes(pending?.op);
 $('recovery').hidden=!pending&&!storageBlocked;
 $('recover').disabled=busy||!pending||storageBlocked||!can(receiptLookup(pending.op).permission);
 $('new-session').hidden=!changed||needsLookup;
 $('new-session').disabled=busy||needsLookup;
 $('new-session').textContent=fileWorkspaceActive()?'서버 재시작 확인 · 복원된 작업공간 열기':'서버 재시작 확인 · 새 시뮬레이션 열기';
 let copy='응답 확인 전에는 새 명령을 보내지 않습니다. 원 요청의 결과를 조회하세요.';
 if(storageBlocked)copy='브라우저 저장소를 사용할 수 없거나 대기 기록이 손상됐습니다. 새 명령을 차단했습니다. 저장소 문제를 해결한 후 새로고침하세요.';
 else if(changed&&pending?.op==='extend_maturity')copy='서버가 재시작되었습니다. 원 만기 연장 기록을 조회하세요. 확인 전에는 UNKNOWN과 쓰기 차단을 유지합니다.';
 else if(changed&&needsLookup)copy='서버가 재시작되었습니다. 원 상환 기록을 명시적으로 조회하세요. 일치하는 기록을 확인할 때까지 UNKNOWN과 쓰기 차단을 유지합니다.';
 else if(changed)copy=fileWorkspaceActive()?'서버가 재시작되어 이전 프로세스의 결과를 확인할 수 없습니다. 이전 결과는 UNKNOWN으로 남습니다. 복원된 작업공간을 열어도 이전 요청은 재전송하지 않습니다.':'서버가 재시작되어 이전 프로세스의 결과를 확인할 수 없습니다. 이전 결과는 UNKNOWN으로 남습니다. 새 시뮬레이션을 열어도 이전 요청은 재전송하지 않습니다.';
 $('recovery-copy').textContent=copy;
}
function fence(){const blocked=busy||!!pending||writesBlocked();document.querySelectorAll('#offer-form button,#offer-form input,#offer-form select,#actions button,#repay,#repay-amount,#unbound-draw').forEach(b=>b.disabled=blocked);document.querySelectorAll('#refresh,#cases button').forEach(b=>b.disabled=busy);if($('role'))$('role').setAttribute('aria-disabled',String(busy&&!refreshInFlight));document.querySelectorAll('[data-op]').forEach(el=>applyRoleGate(el,`command:${el.dataset.op}`,blocked));document.querySelectorAll('[data-permission]').forEach(el=>applyRoleGate(el,el.dataset.permission,busy));recoveryFence();renderRoleBar();deskFence();comparisonControls();}
async function request(path,{current=()=>true,...options}={}){
 const generation=refreshGeneration,headers=new Headers(options.headers||{});
 if(sessionToken&&!headers.has('X-Capital-Token'))headers.set('X-Capital-Token',sessionToken);
 const response=await fetch(path,{...options,headers,signal:AbortSignal.timeout(7000),cache:'no-store'});
 const body=await response.json();
 if(response.ok)return body;
 const knownRejection=response.status>=400&&response.status<500&&typeof body.error==='string';
 const sessionError=knownRejection&&['LOCAL_TOKEN_REQUIRED','SESSION_REQUIRED','ROLE_MISMATCH','SESSION_CHANGED'].includes(body.error);
 const error=Object.assign(Error(body.error||'HTTP_ERROR'),{knownRejection,sessionError,detail:body});
 if(sessionError&&generation===refreshGeneration&&headers.get('X-Capital-Token')===sessionToken&&current(body.error)){
  // Optional reads catch their own failures. A stale session invalidates the whole refresh.
  if(refreshInFlight)refreshSessionError??=error;
  invalidateDeskDiag('세션이 바뀌어 이전 진단 값을 지웠습니다. 페이지를 다시 열어 로컬 세션을 조회하세요.');
 }
 throw error;
}
function validateState(next){const ws=next.workspace;if(next.mode!=='LOCAL_SIMULATION'||next.provenance!=='MOCK_CREDIT_F04_ONLY'||next.funds_executed!==false||!Array.isArray(next.cases)||!next.auth||next.auth.identity!=='NOT_BOUND'||next.auth.authentication!=='NOT_BOUND'||!syntheticRoles.includes(next.auth.role)||typeof next.local_token!=='string'||!next.local_token||!next.auth.permissions)throw Error('INVALID_STATE');if(!ws||(ws.kind!=='MEMORY'&&ws.kind!=='LOCAL_FILE_WORKSPACE')||typeof ws.status!=='string'||!(ws.path===null||typeof ws.path==='string'))throw Error('INVALID_STATE');if(ws.kind==='MEMORY'&&(next.durable!==false||ws.path!==null||ws.status!=='ACTIVE'))throw Error('INVALID_STATE');if(ws.kind==='LOCAL_FILE_WORKSPACE'&&(next.durable!=='LOCAL_FILE_WORKSPACE'||typeof ws.path!=='string'||!ws.path))throw Error('INVALID_STATE');}
async function bindSession(role,current=()=>true){const opened=await request('/api/session',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({role})});if(opened.role!==role||opened.identity!=='NOT_BOUND'||opened.authentication!=='NOT_BOUND'||opened.role_provenance!=='SYNTHETIC_LOCAL_ROLE'||typeof opened.local_token!=='string'||!opened.local_token)throw Error('INVALID_SESSION');if(!current())throw Error('OBSOLETE_REFRESH');sessionToken=opened.local_token;return opened;}
function projectionValid(projection,next){
 if(!projection||projection.instance_id!==next.instance_id||projection.mode!=='LOCAL_PROJECTION_CANDIDATE'||projection.funds_executed!==false||projection.cut!==next.state_digest)return false;
 if(projection.accounting_policy!=='SYNTHETIC_UNADOPTED'||projection.tax!=='NOT_BOUND'||projection.legal!=='NOT_BOUND'||projection.operating_ledger!=='NOT_BOUND'||projection.chart!=='SIMULATION_FIXED_V1'||projection.policy_adopted!==false||projection.workspace_mutated!==false)return false;
 if(!Array.isArray(projection.accounts)||!Array.isArray(projection.entries)||!projection.read_model||!Array.isArray(projection.conservation))return false;
 if(!projection.conservation.length||projection.conservation.some(row=>row.matched!==true))return false;
 try{const debit=projection.accounts.reduce((sum,row)=>sum+BigInt(row.debit_total),0n);const credit=projection.accounts.reduce((sum,row)=>sum+BigInt(row.credit_total),0n);const fromLines=projection.entries.reduce((sum,entry)=>sum+entry.lines.reduce((inner,line)=>inner+BigInt(line.amount),0n),0n);return debit===credit&&fromLines===debit+credit;}catch{return false;}
}
async function loadProjection(next){
 try{const projection=await request('/api/projection');if(!projectionValid(projection,next))return {error:'복식 투영 응답이 현재 상태 절단면 또는 비채택 표기와 맞지 않습니다. 숫자를 운영 원장으로 표시하지 않습니다.'};return {projection};}
 catch{return {error:'복식 투영을 확인하지 못했습니다. 제안 상태는 유지하며 투영 숫자는 표시하지 않습니다.'};}
}
function renderProjection(result){
 const error=$('projection-error'),body=$('projection-body');
 if(!result?.projection){body.hidden=true;error.hidden=false;error.textContent=result?.error||'복식 투영을 표시하지 않습니다.';return;}
 error.hidden=true;body.hidden=false;const projection=result.projection;
 $('projection-cut').textContent=`cut=${projection.cut} · accounting_policy=${projection.accounting_policy} · tax=${projection.tax} · legal=${projection.legal} · operating_ledger=${projection.operating_ledger} · chart=${projection.chart}`;
 let debit=0n,credit=0n;
 $('projection-accounts').replaceChildren(...projection.accounts.map(account=>{debit+=BigInt(account.debit_total);credit+=BigInt(account.credit_total);const tr=document.createElement('tr');for(const value of [account.code,account.label,account.kind,number(account.debit_total),number(account.credit_total),number(account.balance)])tr.append(textElement('td',value));return tr;}));
 $('projection-debit').textContent=number(debit);$('projection-credit').textContent=number(credit);
 const claims=projection.read_model.claims||[],advances=projection.read_model.advances||[];
 $('projection-claims').replaceChildren(...claims.map(row=>{const tr=document.createElement('tr');for(const value of [row.claim_id,row.phase,number(row.gross),number(row.confirmed_cash),number(row.refund_face),number(row.refund_outstanding)])tr.append(textElement('td',value));return tr;}));
 $('projection-payees').replaceChildren(...claims.flatMap(row=>(row.obligations||[]).map(item=>{const tr=document.createElement('tr');for(const value of [row.claim_id,item.payee,number(item.face),number(item.distributed),number(item.outstanding),number(item.recovery_due)])tr.append(textElement('td',value));return tr;})));
 $('projection-advances-empty').hidden=advances.length>0;$('projection-advances-wrap').hidden=advances.length===0;
 $('projection-advances').replaceChildren(...advances.map(row=>{const tr=document.createElement('tr');for(const value of [row.advance_id,row.beneficiary_role,number(row.amount),number(row.drawn),number(row.repaid),number(row.outstanding)])tr.append(textElement('td',value));return tr;}));
 $('projection-checks').textContent=projection.conservation.map(row=>`${row.predicate} · ${row.matched?'일치':'불일치'}`).join('\n');
}
function paintEvidence(evidence){$('evidence-rows').replaceChildren(...evidence.rows.map(row=>{const tr=document.createElement('tr');tr.id=`claim-evidence-${row.claim_id}`;tr.tabIndex=-1;for(const value of [`${row.claim_id} / ${row.phase}`,number(row.gross_face),number(row.confirmed_cash),number(row.distributed_cash),number(row.refund_face),number(row.recovery_due)])tr.append(textElement('td',value));return tr;}));$('evidence-scope').textContent='근거: fixture-v1 고정 스냅샷 3건 + CAPITAL-DEMO-BOOK-V1 합성 북 10건(SYNTHETIC_FIXTURE_PROFILE) · 실제 source cut/자료 전체성: NOT_BOUND · 조회 시각을 은행 관측 시각으로 사용하지 않습니다.';$('evidence-json').textContent=JSON.stringify(evidence,null,2);}
function reconValid(data,next){
 if(!data||data.mode!=='READ_ONLY_RECONCILIATION'||data.funds_executed!==false||data.durable!==false||data.bank_reconciliation!=='NOT_BOUND'||data.workspace_mutated!==false)return false;
 if(data.label!=='SIMULATED'||data.diagnostic!=='LOCAL_ONLY'||data.provider_authenticated_completeness!=='NOT_BOUND'||data.source_cut!=='NOT_BOUND')return false;
 if(data.instance_id!==next.instance_id||!Number.isSafeInteger(data.entry_count)||(data.status!=='MATCHED'&&data.status!=='RECON_MISMATCH'&&data.status!=='WORKSPACE_UNREADABLE'))return false;
 if(data.status==='MATCHED'&&(data.state_digest!==next.state_digest||data.cut!==next.state_digest||data.replay_matched!==true))return false;
 const ids=['receipts_vs_journal_keys','rejected_receipts_absent_from_journal','replay_digest_equals_state_digest','case_fixture_map_vs_journal_offers','projection_totals_vs_case_views','fixtures_digest'];
 if(data.scope?.overlay_state_digest!==undefined)ids.push('overlay_fold_digest_equals_persisted');
 const observed=data.checks?.find(row=>row.id==='recorded_captures_vs_claim_face');
 if(observed){
  ids.push('recorded_captures_vs_claim_face');
  if(!data.scope?.overlay_state_digest||observed.derived!==true||observed.derivation!==observed.id||observed.provenance!=='DERIVED_FROM_UNVERIFIED_ASSERTED'||observed.verification!=='UNVERIFIED_ASSERTED'||observed.label!=='SIMULATED'||!Array.isArray(observed.source_fact_ids)||!observed.source_fact_ids.length||!Array.isArray(observed.claims)||observed.coverage?.completeness!=='NOT_BOUND')return false;
 }
 if(!Array.isArray(data.checks)||(data.status!=='WORKSPACE_UNREADABLE'&&data.checks.map(row=>row.id).join(',')!==ids.join(',')))return false;
 if(!data.checks.every(row=>typeof row.id==='string'&&(row===observed?['MATCH','ASSERTED_MISMATCH','NO_FACTS'].includes(row.status):(row.status==='MATCHED'||row.status==='RECON_MISMATCH'))))return false;
 if(!Array.isArray(data.not_bound)||data.not_bound.length<3||data.not_bound.some(row=>row.status!=='NOT_BOUND'))return false;
 const gaps=data.not_bound.map(row=>row.id);
 if(!gaps.includes('bank_pg_provider_observations')||!gaps.includes('source_cut')||!gaps.includes('completeness'))return false;
 if(!data.scope||data.scope.fixtures_digest!==data.fixtures_digest||data.scope.operation_capacity!==next.operation_capacity||data.scope.capacity_bound!==next.operation_capacity)return false;
 if(data.scope.source_cut!=='NOT_BOUND'||data.scope.completeness!=='NOT_BOUND'||data.scope.cut!==data.cut)return false;
 if(!data.unknown_policy||data.unknown_policy.absent_receipt!=='UNKNOWN_UNRESOLVED'||data.unknown_policy.retry_authorized!==false||data.unknown_policy.resolved_by_reconciliation!==false)return false;
 if(!Array.isArray(data.unknown_unresolved)||data.unknown_unresolved.some(row=>row.outcome!=='UNKNOWN_UNRESOLVED'||row.retry_authorized!==false||row.resolved!==false))return false;
 return true;
}
function statementValid(data,next){
 if(!data||data.mode!=='READ_ONLY_STATEMENT'||data.funds_executed!==false||data.durable!==false||data.workspace_mutated!==false||data.sales_combined!==false)return false;
 if(data.label!=='SIMULATED'||data.primary_and_resale!=='NOT_SUMMED'||data.tax_reporting!=='NOT_BOUND'||data.bank_reconciliation!=='NOT_BOUND')return false;
 if(data.instance_id!==next.instance_id||data.state_digest!==next.state_digest||data.cut!==next.state_digest)return false;
 if(!Array.isArray(data.categories)||data.categories.map(row=>row.id).join(',')!=='approved,exposure,reserved,settlement,refund')return false;
 if(!Array.isArray(data.not_bound)||data.not_bound.length!==3||data.not_bound.some(row=>row.status!=='NOT_BOUND'))return false;
 const gaps=data.not_bound.map(row=>row.id);
 if(gaps.join(',')!=='primary_sales,resale_sales,actual_paid')return false;
 if(data.categories.some(row=>row.primary_sales!==undefined||row.resale_sales!==undefined||row.actual_paid!==undefined))return false;
 if(!data.scope||data.scope.fixtures_digest!==data.fixtures_digest||data.scope.operation_capacity!==next.operation_capacity||data.scope.capacity_bound!==next.operation_capacity)return false;
 if(data.scope.source_cut!=='NOT_BOUND'||data.scope.completeness!=='NOT_BOUND'||data.scope.cut!==data.cut)return false;
 const approved=data.categories[0],exposure=data.categories[1],reserved=data.categories[2],settlement=data.categories[3],refund=data.categories[4];
 if(approved.source!=='SIMULATED'||exposure.source!=='SIMULATED'||reserved.source!=='SIMULATED')return false;
 if(settlement.source!=='READ_ONLY_FIXTURE'||refund.source!=='READ_ONLY_FIXTURE')return false;
 try{return BigInt(approved.total)>=0n&&BigInt(exposure.drawn)>=0n&&BigInt(exposure.repaid)>=0n&&BigInt(exposure.outstanding)>=0n&&BigInt(settlement.confirmed)>=0n&&BigInt(settlement.distributed)>=0n&&BigInt(refund.refund_face)>=0n&&BigInt(refund.refund_outstanding)>=0n;}catch{return false;}
}
function renderReconciliation(result){
 const error=$('recon-error'),body=$('recon-body');
 if(!result?.report){body.hidden=true;error.hidden=false;error.textContent=result?.error||'대사 예외를 표시하지 않습니다.';return;}
 error.hidden=true;body.hidden=false;const data=result.report;
 $('recon-scope').textContent=`cut=${data.cut} · fixtures_digest=${data.fixtures_digest} · capacity_bound=${data.scope.capacity_bound} · source_cut=NOT_BOUND · completeness=NOT_BOUND · ${data.label}`;
 const matched=data.status==='MATCHED';
 const observed=data.checks.find(row=>row.id==='recorded_captures_vs_claim_face');
 $('recon-summary').textContent=matched?`재생 무결성 MATCHED · 항목 ${data.entry_count} · 은행 대사 아님${observed?` · UNVERIFIED_ASSERTED ${observed.status} · 관측 ${observed.coverage.observed_claims}/${observed.coverage.total_claims} · completeness=NOT_BOUND`:''}`:`상태 ${data.status} · 은행 대사 아님`;
 $('recon-checks').replaceChildren(...data.checks.map(row=>{const tr=document.createElement('tr');const id=textElement('td',row.id);const status=textElement('td',row.status,row.status==='MATCHED'?'':'mismatch');tr.append(id,status);return tr;}));
 $('recon-gaps').replaceChildren(...data.not_bound.map(row=>{const li=document.createElement('li');li.textContent=`${row.id} · ${row.status} · ${row.meaning||''}`;return li;}));
 const unknown=data.unknown_unresolved||[];
 $('recon-unknown').textContent=unknown.length?unknown.map(row=>`${row.operation_id} · ${row.outcome} · retry_authorized=false · resolved=false`).join('\n'):'없는 receipt는 UNKNOWN_UNRESOLVED이며 해소하거나 재시도하지 않습니다.';
 if($('reconciliation-result'))$('reconciliation-result').textContent=matched?`재생 일치 · 항목 ${data.entry_count} · 은행 대사 아님`:`재생 불일치 · 항목 ${data.entry_count} · 은행 대사 아님`;
}
function renderStatement(result){
 const error=$('statement-error'),body=$('statement-body');
 if(!result?.statement){body.hidden=true;error.hidden=false;error.textContent=result?.error||'명세서를 표시하지 않습니다.';return;}
 error.hidden=true;body.hidden=false;const data=result.statement;
 $('statement-scope').textContent=`cut=${data.cut} · fixtures_digest=${data.fixtures_digest} · capacity_bound=${data.scope.capacity_bound} · source_cut=NOT_BOUND · completeness=NOT_BOUND · ${data.label} · primary_and_resale=${data.primary_and_resale}`;
 const byId=Object.fromEntries(data.categories.map(row=>[row.id,row]));
 const approved=byId.approved,exposure=byId.exposure,reserved=byId.reserved,settlement=byId.settlement,refund=byId.refund;
 $('statement-approved').replaceChildren(...(approved.rows.length?approved.rows:[]).map(row=>{const tr=document.createElement('tr');for(const value of [row.advance_id,row.phase,number(row.amount)])tr.append(textElement('td',value));return tr;}));
 $('statement-approved-total').textContent=approved.rows.length?`승인액 합계 ${number(approved.total)} · SIMULATED · 매출 합산 아님`:'승인된 제안이 없습니다.';
 $('statement-exposure').replaceChildren(...exposure.rows.map(row=>{const tr=document.createElement('tr');for(const value of [row.advance_id,number(row.drawn),number(row.repaid),number(row.outstanding)])tr.append(textElement('td',value));return tr;}));
 $('statement-exposure-total').textContent=`기록된 노출 ${number(exposure.drawn)} · 상환 메모 ${number(exposure.repaid)} · 남은 노출 ${number(exposure.outstanding)} · SIMULATED`;
 $('statement-reserved').replaceChildren(...reserved.rows.map(row=>{const tr=document.createElement('tr');for(const value of [row.advance_id,row.claim_id,number(row.reserved_open)])tr.append(textElement('td',value));return tr;}));
 $('statement-reserved-total').textContent=reserved.consistent?`예약 액면 ${number(reserved.total)} · 같은 청구는 한 번 · SIMULATED`:'예약 액면이 청구마다 달라 합계를 만들지 않습니다.';
 $('statement-settlement').replaceChildren(...settlement.rows.map(row=>{const tr=document.createElement('tr');for(const value of [row.claim_id,row.phase,number(row.confirmed_cash),number(row.distributed_cash)])tr.append(textElement('td',value));return tr;}));
 $('statement-settlement-total').textContent=`확인 현금 ${number(settlement.confirmed)} · 목 배정 ${number(settlement.distributed)} · READ_ONLY_FIXTURE · 매출에 더하지 않음`;
 $('statement-refund').replaceChildren(...refund.rows.map(row=>{const tr=document.createElement('tr');for(const value of [row.claim_id,number(row.refund_face),number(row.refund_accepted),number(row.refund_outstanding)])tr.append(textElement('td',value));return tr;}));
 $('statement-refund-total').textContent=`환불 액면 ${number(refund.refund_face)} · 미이행 ${number(refund.refund_outstanding)} · READ_ONLY_FIXTURE`;
 $('statement-sales').replaceChildren(...data.not_bound.map(row=>{const li=document.createElement('li');li.textContent=`${row.id} · ${row.status} · ${row.meaning||''}`;return li;}),textElement('li','최초 판매와 리셀은 합산하지 않습니다. actual_paid는 NOT_BOUND입니다.'));
}
async function loadDiagnostics(next,current){
 const reconDecision=next.auth.permissions['reconciliation:read'];
 const statementDecision=next.auth.permissions['statement:read'];
 let recon,statement;
 if(!reconDecision?.allowed)recon={error:reconDecision?.reason||`${next.auth.role} 역할은 reconciliation:read 권한이 없습니다.`};
 else{try{const body=await request('/api/reconciliation');recon=reconValid(body,next)?{report:body}:{error:'대사 예외 응답이 현재 절단면 또는 NOT_BOUND 표기와 맞지 않습니다. 숫자를 은행 대사로 표시하지 않습니다.'};}catch{recon={error:'대사 예외를 확인하지 못했습니다. 제안 상태는 유지하며 검사 결과를 표시하지 않습니다.'};}}
 if(!current())return null;
 if(!statementDecision?.allowed)statement={error:statementDecision?.reason||`${next.auth.role} 역할은 statement:read 권한이 없습니다.`};
 else{try{const body=await request('/api/statement');statement=statementValid(body,next)?{statement:body}:{error:'명세서 응답이 현재 절단면 또는 NOT_BOUND 표기와 맞지 않습니다. 최초 판매와 리셀을 합산하지 않습니다.'};}catch{statement={error:'명세서를 확인하지 못했습니다. 제안 상태는 유지하며 금액을 표시하지 않습니다.'};}}
 return {recon,statement};
}
let refreshInFlight=false,refreshDone=Promise.resolve(),refreshGeneration=0,sessionGeneration=0;
let refreshSessionError=null;
function invalidateRefresh(){refreshGeneration++;deskEpoch++;}
function refresh(){
 invalidatePaymentPreview();
 paymentNeedsRefresh=true;
 invalidateSlices('STALE_REFRESH · 상태 재조회 중; 이전 견적 없음');
 typeof invalidateInterestTrace==='function'&&invalidateInterestTrace('refresh');
 invalidateComparison();
 deskEpoch++;
 const generation=++refreshGeneration,session=sessionGeneration,role=currentRole(),open=deskOpen();
 const current=()=>generation===refreshGeneration&&session===sessionGeneration&&role===currentRole()&&open===deskOpen();
 refreshSessionError=null;
 refreshInFlight=true;
 fence();
 const task=(async()=>{
  try{
   await refreshCore(()=>current()&&!refreshSessionError);
   if(current()&&refreshSessionError)throw refreshSessionError;
   return current();
  }
  catch(error){
   if(!current())return false;
   paymentNeedsRefresh=true;
   invalidateDeskDiag('새로고침에 실패해 이전 진단 값을 지웠습니다. 진단 새로고침으로 다시 조회하세요.');
   invalidateSlices(sliceReadError(error));
   if(open&&!deskData)$('desk-error').textContent='운영 데스크를 조회하지 못했습니다.';
   throw error;
  }finally{if(generation===refreshGeneration){refreshInFlight=false;busy=false;fence();}}
 })();
 refreshDone=task.catch(()=>{});
 return task;
}
async function refreshCore(current){
 const clearIfRestarted=next=>{
  if(state&&next.instance_id!==state.instance_id)invalidateDeskDiag('세션이 바뀌어 이전 진단 값을 지웠습니다. 진단 새로고침으로 다시 조회하세요.');
 };
 let next=await request('/api/state');
 if(!current())return;
 validateState(next);
 clearIfRestarted(next);
 if(!sessionToken)sessionToken=next.local_token;
 if(next.auth.role!==currentRole()){
  await bindSession(currentRole(),current);
  if(!current())return;
  next=await request('/api/state');
  if(!current())return;
  validateState(next);
  clearIfRestarted(next);
  if(next.auth.role!==currentRole())throw Error('INVALID_STATE');
 }
 sessionToken=next.local_token;
 const projectionDecision=next.auth.permissions['projection:read'];
 let projection,evidence;
 if(!projectionDecision?.allowed){
  projection={error:projectionDecision?.reason||`${next.auth.role} 역할은 projection:read 권한이 없습니다.`};
 }else{
  evidence=await request('/api/evidence');
  if(!current())return;
  if(evidence.instance_id!==next.instance_id||evidence.provenance!=='MOCK_SETTLEMENT_ONLY'||evidence.funds_executed!==false)throw Error('INVALID_EVIDENCE');
  projection=await loadProjection(next);
  if(!current())return;
 }
 const diagnostics=await loadDiagnostics(next,current);if(!current())return;
 const terms=await loadTerms(next);if(!current())return;
 const policyView=await loadPolicy(next,current);if(!current())return;
 const portfolio=await loadPortfolio(next);if(!current())return;
 const riskView=deskOpen()?null:await loadRisk(next);if(!current())return;
 const deskView=deskOpen()?await loadDesk(next,evidence,diagnostics.recon,current):null;
 if(!current())return;
 paymentNeedsRefresh=false;
 state=next;deskData=deskView;diagUnavailable=null;
 sliceChoices(evidence);
 if(evidence)paintEvidence(evidence);
 else{$('evidence-rows').replaceChildren();$('evidence-json').textContent='';$('evidence-scope').textContent=projection.error;}
 renderProjection(projection);renderReconciliation(diagnostics.recon);renderStatement(diagnostics.statement);renderTerms(terms);renderPortfolio(portfolio);renderRisk(riskView);renderPolicy(policyView);resolveSelection();render();renderDesk();void loadDeskCase();void loadCaseTerms();void loadCaseSetoff();void loadCaseUnderwrite();void loadCandidateUnderwrite();
 await Promise.all([loadComparisonCatalogue(),deskOpen()?loadSlices():undefined]);
}
// risk-scenario-desk: display-only reads; no financial arithmetic.
const comparison={epoch:0,suspended:true,selectedId:'',snapshot:null,scenario:null,catalogue:null,status:'idle',refreshRequired:false};
const comparisonIds=['largest-advance-default','refund-shock','all-watch-breach','concentration-cap-hit'];
const comparisonDigest=value=>typeof value==='string'&&/^[0-9a-f]{64}$/.test(value);
function comparisonAllowed(){return ['organizer','auditor'].includes(currentRole())&&state?.auth?.role===currentRole()&&can('projection:read');}
function comparisonClear(status,message){
 comparison.status=status;comparison.scenario=null;
 $('risk-comparison-results').replaceChildren();$('risk-comparison-details').replaceChildren();
 $('risk-comparison-status').textContent=message;
 $('risk-comparison').dataset.status=status;
}
function invalidateComparison(){
 comparison.epoch++;comparison.suspended=true;comparison.snapshot=null;comparison.catalogue=null;
 comparison.refreshRequired=false;$('risk-comparison-select').replaceChildren();
 comparisonClear('idle','상태 재조회 중 · 비교를 다시 캡처하세요.');
 comparisonControls();
}
function comparisonControls(){
 const unavailable=comparison.suspended||!comparisonAllowed()||!comparison.catalogue;
 $('risk-comparison-select').disabled=unavailable;
 // aria-disabled keeps the explicit refresh control focused during an async read.
 $('risk-comparison-refresh').setAttribute('aria-disabled',String(comparison.suspended||!comparisonAllowed()||comparison.status==='loading'||busy));
}
function comparisonEnvelope(body,instance){
 return body?.instance_id===instance&&body.funds_executed===false&&body.workspace_mutated===false&&body.write_authorized===false;
}
function comparisonSimulation(body,mode){
 return body?.mode===mode&&body.provisional===true&&body.policy_adopted===false&&body.accounting_policy==='SYNTHETIC_UNADOPTED'
  &&['BOUND','NOT_BOUND'].includes(body.status)&&typeof body.label==='string'&&Number.isSafeInteger(body.sim_day)&&(typeof body.terms_version==='string'||(body.status==='NOT_BOUND'&&body.terms_version===null));
}
function comparisonDataValid(value){
 if(value===null||typeof value==='string'||typeof value==='boolean')return true;
 if(typeof value==='number')return Number.isSafeInteger(value);
 if(Array.isArray(value))return value.every(comparisonDataValid);
 return !!value&&typeof value==='object'&&Object.entries(value).every(([key,child])=>
  (!['funds_executed','workspace_mutated','write_authorized','policy_adopted','applied','enforced'].includes(key)||child===false)&&comparisonDataValid(child));
}
function comparisonScenarioEnvelope(body,instance){
 return comparisonDataValid(body)&&comparisonEnvelope(body,instance)&&comparisonSimulation(body,'SIMULATED_WHATIF')&&body.applied===false&&body.enforced===false;
}
// Check the required rendered structure. All supplied leaves remain server values;
// null is an unavailable value, never a numeric default.
function comparisonShape(value,shape){
 if(shape==='number')return value===null||Number.isSafeInteger(value);
 if(shape==='string')return typeof value==='string';
 if(shape==='boolean')return typeof value==='boolean';
 if(Array.isArray(shape))return Array.isArray(value)&&value.every(row=>comparisonShape(row,shape[0]));
 return !!value&&typeof value==='object'&&!Array.isArray(value)&&Object.entries(shape).every(([key,child])=>Object.hasOwn(value,key)&&comparisonShape(value[key],child));
}
const comparisonCapShape={status:'string',rows:[{cap:'string',cap_krw:'number',used_krw:'number',utilization_permille:'number',remaining_krw:'number',breached:'boolean'}]};
const comparisonRiskShape={totals:{advances_drawn:'number',advances_open:'number',outstanding_krw:'number'},
 by_tier:[{tier:'string',advances:'number',outstanding_krw:'number',share_permille:'number'}],
 maturity_buckets:{rows:[{id:'string',advances:'number',outstanding_krw:'number'}]},
 overdue_aging:{rows:[{id:'string',advances:'number',outstanding_krw:'number'}]},
 concentration:{hhi_permille:'number',beneficiaries:[{role:'string',outstanding_krw:'number',share_permille:'number'}],caps:comparisonCapShape},
 reserve:{status:'string',label:'string',requirement_krw:'number',unrated_outstanding_krw:'number',applied:'boolean',rows:[{bucket:'string',bps:'number',outstanding_krw:'number',provision_krw:'number'}]},
 stress:{status:'string',label:'string',applied:'boolean',shocks_bps:['number'],baseline:{margin_call_count:'number'},coverage:{assessed:'number',drawn_open_advances:'number'},rows:[{shock_bps:'number',shocked_eligible_face_krw:'number',margin_call_count:'number',called_outstanding_krw:'number',shortfall_krw:'number'}]},
 reconciliation:{matched:'boolean'}};
const comparisonCovenantShape={totals:{advances:'number',clear:'number',watch:'number',breach:'number',outstanding_krw:'number',flagged_outstanding_krw:'number'},
 advances:[{advance_id:'string',phase:'string',status:'string',outstanding_krw:'number',maturity_day:'number',days_to_maturity:'number',days_past_maturity:'number',reasons:[{code:'string',severity:'string',detail:'string'}],applied:'boolean',enforced:'boolean'}],
 caps:comparisonCapShape,reserve:{status:'string',requirement_krw:'number',funding_source:'string',coverage:'string',coverage_reason:'string',applied:'boolean'},enforced:'boolean',reconciliation:{matched:'boolean'}};
function comparisonFoldValid(risk,covenants){
 return comparisonSimulation(risk,'SIMULATED_RISK_ANALYTICS')&&risk.status==='BOUND'&&comparisonDigest(risk.risk_digest)
  &&comparisonSimulation(covenants,'SIMULATED_COVENANT_WATCH')&&covenants.status==='BOUND'&&comparisonDigest(covenants.covenant_digest)
  &&comparisonShape(risk,comparisonRiskShape)&&comparisonShape(covenants,comparisonCovenantShape)
  &&risk.reserve.applied===false&&risk.stress.applied===false&&covenants.enforced===false&&covenants.reserve.applied===false
  &&covenants.advances.every(row=>row.applied===false&&row.enforced===false)
  &&risk.reconciliation.matched===true&&covenants.reconciliation.matched===true;
}
function comparisonSnapshotValid(body,instance){
 return comparisonDataValid(body)&&comparisonEnvelope(body,instance)&&body.format==='KIX_CAPITAL_PORTFOLIO_SNAPSHOT_V1'&&body.label==='SIMULATED'
  &&body.authenticated_source_cut==='NOT_BOUND'
  &&(body.status==='INCOMPLETE'||(comparisonDigest(body.snapshot_digest)&&comparisonDigest(body.cut?.state_digest)&&comparisonDigest(body.cut?.overlay_state_digest)&&Number.isSafeInteger(body.cut?.sim_day)))
  &&['COMPLETE','INCOMPLETE'].includes(body.status)&&typeof body.complete==='boolean'&&Array.isArray(body.completeness?.reasons)
  &&body.completeness.reasons.every(reason=>typeof reason==='string');
}
function comparisonMatches(snapshot,scenario){
 return snapshot.status==='COMPLETE'&&snapshot.complete===true&&snapshot.completeness.reasons.length===0
  &&snapshot.completeness.sections?.risk==='AVAILABLE'&&snapshot.completeness.sections?.covenants==='AVAILABLE'
  &&comparisonFoldValid(snapshot.risk,snapshot.covenants)
  &&scenario.observed_state_digest===snapshot.cut.state_digest&&scenario.sim_day===snapshot.cut.sim_day
  &&snapshot.risk.sim_day===snapshot.cut.sim_day&&snapshot.covenants.sim_day===snapshot.cut.sim_day
  &&scenario.terms_version===snapshot.risk.terms_version&&scenario.terms_version===snapshot.covenants.terms_version
  &&comparisonDigest(scenario.reconciliation?.baseline_risk_digest)&&comparisonDigest(scenario.reconciliation?.baseline_covenant_digest)
  &&scenario.reconciliation.baseline_risk_digest===snapshot.risk.risk_digest
  &&scenario.reconciliation.baseline_covenant_digest===snapshot.covenants.covenant_digest&&scenario.reconciliation.matched===true;
}
async function loadComparisonCatalogue(){
 comparison.suspended=false;
 if(!comparisonAllowed()){comparisonClear('forbidden',`${currentRole()} · projection:read 권한 없음 · 비교 요청을 보내지 않습니다.`);comparisonControls();return;}
 const epoch=++comparison.epoch,role=currentRole(),instance=state.instance_id;
 const current=()=>epoch===comparison.epoch&&!comparison.suspended&&comparisonAllowed()&&currentRole()===role&&state.instance_id===instance;
 try{
  const body=await request('/api/risk/scenarios',{current});if(!current())return;
  if(!comparisonScenarioEnvelope(body,instance)||!Array.isArray(body.scenarios)||body.scenarios.map(row=>row.scenario_id).join(',')!==comparisonIds.join(',')
   ||body.scenarios.some(row=>typeof row.title!=='string'||typeof row.assumption!=='string'||row.applied!==false||row.enforced!==false))throw Error('INVALID_CATALOGUE');
  comparison.catalogue=body;
  $('risk-comparison-select').replaceChildren(...body.scenarios.map(row=>{const option=textElement('option',`${row.scenario_id} · ${row.title}`);option.value=row.scenario_id;return option;}));
  if(!comparisonIds.includes(comparison.selectedId))comparison.selectedId=comparisonIds[0];
  $('risk-comparison-select').value=comparison.selectedId;
  comparisonClear('idle',`SIMULATED_WHATIF · ${body.status} · ${body.reason??'명시적으로 기준선을 캡처하세요.'}`);
 }catch{if(current())comparisonClear('error','시나리오 목록 조회 실패 · 비교 캡처 버튼으로 다시 조회하세요.');}
 finally{if(current())comparisonControls();}
}
function comparisonValue(value){
 if(value===null||value===undefined)return 'unavailable';
 return typeof value==='number'?number(value):String(value);
}
// Stable server row identifiers align rows even when a scenario injects an advance.
function comparisonLeaves(value,path='',out=new Map()){
 if(Array.isArray(value)){
  if(!value.length)out.set(path,'[]');
  for(const [index,row] of value.entries()){
   const key=row&&typeof row==='object'?(row.advance_id??row.cap??row.tier??row.bucket??row.id??row.role??row.shock_bps??index):index;
   comparisonLeaves(row,`${path}[${key}]`,out);
  }
 }else if(value!==null&&typeof value==='object'){
  for(const [key,child] of Object.entries(value))comparisonLeaves(child,path?`${path}.${key}`:key,out);
 }else out.set(path,value);
 return out;
}
function comparisonTable(title,baseline,scenario){
 const wrap=document.createElement('div');wrap.className='table-wrap';wrap.tabIndex=0;wrap.setAttribute('role','region');wrap.setAttribute('aria-label',title);
 const table=document.createElement('table');table.append(textElement('caption',title));
 const head=document.createElement('thead'),header=document.createElement('tr');
 for(const label of ['서버 필드 / 합성 KRW·bps·‰','Baseline · captured','Scenario · hypothetical']){const th=textElement('th',label);th.scope='col';header.append(th);}head.append(header);table.append(head);
 const left=comparisonLeaves(baseline),right=comparisonLeaves(scenario),body=document.createElement('tbody');
 for(const key of new Set([...left.keys(),...right.keys()])){const row=document.createElement('tr'),label=textElement('th',key);label.scope='row';row.append(label,textElement('td',comparisonValue(left.get(key))),textElement('td',comparisonValue(right.get(key))));body.append(row);}
 table.append(body);wrap.append(table);return wrap;
}
function renderComparison(snapshot,scenario){
 const results=$('risk-comparison-results');
 results.append(comparisonTable('Risk totals',snapshot.risk.totals,scenario.risk.totals),comparisonTable('Covenant totals',snapshot.covenants.totals,scenario.covenants.totals));
 for(const [title,left,right] of [
  ['Tier / maturity / aging',{by_tier:snapshot.risk.by_tier,maturity:snapshot.risk.maturity_buckets,aging:snapshot.risk.overdue_aging},{by_tier:scenario.risk.by_tier,maturity:scenario.risk.maturity_buckets,aging:scenario.risk.overdue_aging}],
  ['Concentration / caps',snapshot.risk.concentration,scenario.risk.concentration],
  ['Reserve / stress',{reserve:snapshot.risk.reserve,stress:snapshot.risk.stress},{reserve:scenario.risk.reserve,stress:scenario.risk.stress}],
  ['Covenant advances / reasons',snapshot.covenants.advances,scenario.covenants.advances],
  ['Covenant reserve / caps',{reserve:snapshot.covenants.reserve,caps:snapshot.covenants.caps},{reserve:scenario.covenants.reserve,caps:scenario.covenants.caps}],
  ['Server reconciliation',{risk:snapshot.risk.reconciliation,covenants:snapshot.covenants.reconciliation},{risk:scenario.risk.reconciliation,covenants:scenario.covenants.reconciliation}],
 ]){const detail=document.createElement('details');detail.append(textElement('summary',title),comparisonTable(title,left,right));results.append(detail);}
 $('risk-comparison-details').append(textElement('p',`snapshot_digest ${snapshot.snapshot_digest} · baseline risk_digest ${snapshot.risk.risk_digest} · baseline covenant_digest ${snapshot.covenants.covenant_digest} · whatif_digest ${scenario.whatif_digest}`),
  textElement('pre',JSON.stringify({cut:snapshot.cut,reconciliation:scenario.reconciliation},null,2)));
}
async function captureComparison(capture){
 if(comparison.suspended||!comparisonAllowed()||busy)return;
 if(!comparison.catalogue){
  const loading=loadComparisonCatalogue(),catalogueEpoch=comparison.epoch;await loading;
  if(catalogueEpoch!==comparison.epoch||!comparison.catalogue||comparison.suspended||!comparisonAllowed()||busy)return;
 }
 if(!capture&&comparison.refreshRequired)return;
 if(!capture&&!comparison.snapshot){comparisonClear('idle','선택됨 · 비교 캡처 버튼으로 기준선을 캡처하세요.');return;}
 const epoch=++comparison.epoch,role=currentRole(),instance=state.instance_id,id=comparison.selectedId;
 const current=()=>epoch===comparison.epoch&&!comparison.suspended&&comparisonAllowed()&&role===currentRole()&&instance===state.instance_id&&id===comparison.selectedId;
 comparisonClear('loading','SIMULATED_WHATIF · 읽기 전용 비교 조회 중');comparisonControls();
 try{
  let snapshot=comparison.snapshot;
  if(capture){snapshot=await request(`/api/portfolio/snapshot?instance_id=${encodeURIComponent(instance)}`,{current});if(!current())return;if(!comparisonSnapshotValid(snapshot,instance))throw Error('INVALID_SNAPSHOT');comparison.snapshot=snapshot;}
  const scenario=await request(`/api/risk/scenarios/${encodeURIComponent(id)}`,{current});if(!current())return;
  if(!comparisonScenarioEnvelope(scenario,instance)||scenario.scenario?.scenario_id!==id||typeof scenario.scenario.title!=='string'||typeof scenario.scenario.assumption!=='string'||typeof scenario.evaluated!=='boolean')throw Error('INVALID_SCENARIO');
  const metadata=()=>{$('risk-comparison-details').append(textElement('p',`${scenario.scenario.title} · ${scenario.scenario.assumption}`));};
  if(scenario.status==='NOT_BOUND'){
   if(typeof scenario.reason!=='string')throw Error('INVALID_REASON');
   comparisonClear('unavailable',`NOT_BOUND · ${scenario.reason}`);metadata();
   if(snapshot.status==='INCOMPLETE')$('risk-comparison-details').append(textElement('p',`INCOMPLETE · ${snapshot.completeness.reasons.join(' · ')}`));
   return;
  }
  if(snapshot.status!=='COMPLETE'||!snapshot.complete){comparisonClear('unavailable',`INCOMPLETE · ${snapshot.completeness.reasons.join(' · ')} · 명시적으로 새로 캡처하세요.`);metadata();return;}
  if(!comparisonMatches(snapshot,scenario)){
   comparison.refreshRequired=true;comparisonClear('stale','REFRESH_REQUIRED · baseline risk/covenant digest 또는 captured cut 불일치 · 비교를 명시적으로 새로 캡처하세요.');return;
  }
  if(scenario.evaluated===false){
   if(typeof scenario.unevaluated_reason!=='string')throw Error('INVALID_REASON');
   comparisonClear('unavailable',`not evaluated · ${scenario.unevaluated_reason}`);metadata();if(capture)comparison.refreshRequired=false;return;
  }
  if(!comparisonDigest(scenario.whatif_digest)||!comparisonFoldValid(scenario.risk,scenario.covenants)||!scenario.target||typeof scenario.target!=='object'||!scenario.assumption_detail||typeof scenario.assumption_detail!=='object'
   ||!comparisonShape(scenario.reconciliation,{baseline_outstanding_krw:'number',assumption_delta_krw:'number',scenario_outstanding_krw:'number',matched:'boolean'})
   ||scenario.risk.terms_version!==scenario.terms_version||scenario.covenants.terms_version!==scenario.terms_version||scenario.risk.sim_day!==scenario.covenants.sim_day)throw Error('INVALID_RESULTS');
  if(capture)comparison.refreshRequired=false;
  comparisonClear('ready',`SIMULATED_WHATIF · SYNTHETIC_UNADOPTED · captured sim_day ${snapshot.cut.sim_day} · projected sim_day ${scenario.risk.sim_day} · authenticated source cut NOT_BOUND · 캡처된 비교이며 자동 갱신하지 않습니다.`);
  comparison.scenario=scenario;metadata();
  $('risk-comparison-details').append(textElement('pre',JSON.stringify({target:scenario.target,assumption_detail:scenario.assumption_detail},null,2)));
  renderComparison(snapshot,scenario);
 }catch{if(current())comparisonClear('error','비교 조회/검증 실패 · 결과를 표시하지 않습니다. 비교 캡처 버튼으로 다시 조회하세요.');}
 finally{if(current())comparisonControls();}
}
$('risk-comparison-select').addEventListener('change',()=>{comparison.selectedId=$('risk-comparison-select').value;if(comparison.refreshRequired){comparison.epoch++;comparisonClear('stale','REFRESH_REQUIRED · 비교를 명시적으로 새로 캡처하세요.');comparisonControls();return;}void captureComparison(false);});
$('risk-comparison-refresh').addEventListener('click',()=>{if(comparison.status!=='loading')void captureComparison(true);});
// /risk-scenario-desk

const OVERLAY_LABEL='simulated overlay — not vendor FSM arithmetic, not an offer';
const POLICY_LABEL='simulated policy application — not executed distribution, not bank movement';
let termsEpoch=0;
function termsQuery(){
 const params=new URLSearchParams({instance_id:state.instance_id,draw_day:$('terms-draw-day').value,as_of_day:$('terms-as-of-day').value});
 const expected=$('terms-settlement-day').value;
 if(expected!=='')params.set('expected_settlement_cash_day',expected);
 return params;
}
function paintTermsFacts(body){
 const rows=[];
 const push=(label,value)=>{if(value!==undefined&&value!==null&&value!=='')rows.push([label,String(value)]);};
 push('status',body.status);push('reason',body.reason);push('tier',body.tier);push('principal',body.principal);
 const schedule=body.schedule||{};
 if(schedule.status==='BOUND'){push('term_days',schedule.term_days);push('maturity_day',schedule.maturity_day);push('grace_days',schedule.grace_days);push('default_eligible_day',schedule.default_eligible_day);push('writeoff_day',schedule.writeoff_day);push('schedule_source',schedule.source);}
 else push('schedule',schedule.reason||schedule.status);
 const accrual=body.accrual||{};
 if(accrual.status==='BOUND'){push('exact',accrual.exact);push('interest_krw',accrual.interest_krw);push('all_in_bps_annual',accrual.all_in_bps_annual);push('cap_ok',accrual.cap_ok);push('fee_bps_charged',accrual.fee_bps_charged);push('assumption',accrual.assumption);}
 else push('accrual',accrual.reason||accrual.status);
 const collateral=body.collateral||{};
 if(collateral.status==='BOUND'){push('rung',collateral.rung);push('synthetic',collateral.synthetic);push('real_funds_minimum',collateral.real_funds_minimum);push('collateral_perfected',collateral.flags&&collateral.flags.collateral_perfected);push('external_pledge_complete',collateral.flags&&collateral.flags.external_pledge_complete);push('priority_bound',collateral.flags&&collateral.flags.priority_bound);}
 else push('collateral',collateral.reason||collateral.status);
 const base=body.borrowing_base||{};
 if(base.status==='BOUND'){push('eligible_face',base.eligible_face);push('advance_rate_bps',base.advance_rate_bps);push('base_krw',base.base_krw);push('margin_call',base.margin_call);}
 else push('borrowing_base',base.reason||base.status);
 const reserve=body.reserve_provision||{};
 if(reserve.status==='BOUND'){push('bucket',reserve.bucket);push('provision_bps',reserve.provision_bps);push('provision_krw',reserve.provision_krw);push('funding_source',reserve.funding_source);push('reserve_applied',reserve.applied);}
 else push('reserve_provision',reserve.reason||reserve.status);
 const echo=body.not_applied||{};
 if(echo.status)push('not_applied',echo.reason||echo.status);
 else{if(echo.underwriting_depth)push('underwriting_applied',echo.underwriting_depth.applied);if(echo.collateral_execution)push('execution_applied',echo.collateral_execution.applied);}
 $('case-terms-facts').replaceChildren(...rows.flatMap(([label,value])=>[textElement('dt',label),textElement('dd',value)]));
}
async function loadTerms(next){
 const decision=next.auth.permissions['projection:read'];
 if(!decision?.allowed)return {error:decision?.reason||`${next.auth.role} 역할은 projection:read 권한이 없습니다.`};
 try{
  const body=await request('/api/terms');
  if(body.label!==OVERLAY_LABEL||body.mode!=='SIMULATED_OVERLAY'||body.funds_executed!==false||body.workspace_mutated!==false||body.write_authorized!==false||body.instance_id!==next.instance_id||body.observed_state_digest!==next.state_digest||body.provisional!==true)return {error:'조건 오버레이 응답이 라벨 또는 절단면과 맞지 않습니다. 청약으로 표시하지 않습니다.'};
  return {terms:body};
 }catch{return {error:'조건 오버레이를 확인하지 못했습니다. 제안 상태는 유지합니다.'};}
}
function policyEnvelopeOk(body, next){
 return body&&body.label===POLICY_LABEL&&body.mode==='SIMULATED_POLICY_APPLICATION'&&body.funds_executed===false&&body.workspace_mutated===false&&body.write_authorized===false&&body.instance_id===next.instance_id&&body.observed_state_digest===next.state_digest&&body.provisional===true;
}
async function loadPolicy(next,current){
 const decision=next.auth.permissions['projection:read'];
 if(!decision?.allowed)return {error:decision?.reason||`${next.auth.role} 역할은 projection:read 권한이 없습니다.`};
 try{
  const status=await request('/api/policy');
  if(!current())return null;
  const simulation=await request('/api/policy/simulation');
  if(!policyEnvelopeOk(status, next)||!policyEnvelopeOk(simulation, next))return {error:'정책 시뮬레이션 응답이 라벨 또는 절단면과 맞지 않습니다. 실행된 배분으로 표시하지 않습니다.'};
  if((simulation.unsupported||[]).some(item=>item.computed!==false||item.status!=='UNSUPPORTED_BY_PINNED_FSM'))return {error:'표현할 수 없는 정책 항목이 계산된 것처럼 보입니다. 숫자를 표시하지 않습니다.'};
  return {status, simulation};
 }catch{return {error:'정책 시뮬레이션을 확인하지 못했습니다. 작업 장부는 유지합니다.'};}
}
function renderPolicy(result){
 const error=$('policy-error');
 const head=$('policy-head');
 const body=$('policy-body');
 const unsupported=$('policy-unsupported');
 if(!result?.simulation){
  error.hidden=false;error.textContent=result?.error||'정책을 표시하지 않습니다.';
  $('policy-label').textContent='';$('policy-outcome').textContent='';$('policy-version').textContent='';
  head.replaceChildren();body.replaceChildren();unsupported.replaceChildren();return;
 }
 error.hidden=true;
 const simulation=result.simulation;
 $('policy-label').textContent=simulation.label;
 $('policy-outcome').textContent=simulation.reason?`${simulation.outcome} · ${simulation.reason}`:simulation.outcome;
 $('policy-version').textContent=simulation.policy_version||'';
 const header=document.createElement('tr');
 header.append(textElement('th','수취인'));
 for(const column of simulation.comparison){
  const cell=textElement('th',`${column.kind} · ${column.id} · ${column.order.join(' → ')}`);
  cell.dataset.kind=column.kind;cell.dataset.id=column.id;header.append(cell);
 }
 head.replaceChildren(header);
 const payees=[];
 for(const column of simulation.comparison)for(const line of column.per_payee)if(!payees.includes(line.payee))payees.push(line.payee);
 body.replaceChildren(...payees.map(payee=>{
  const row=document.createElement('tr');
  row.append(textElement('th',payee));
  for(const column of simulation.comparison){
   const line=column.per_payee.find(item=>item.payee===payee);
   const cell=textElement('td',line?`${line.distributed} / ${line.face} · 잔여 ${line.outstanding}`:'');
   cell.dataset.kind=column.kind;cell.dataset.payee=payee;row.append(cell);
  }
  return row;
 }));
 unsupported.replaceChildren(...(simulation.unsupported||[]).map(item=>textElement('li',`${item.item}: ${item.status} · computed ${item.computed} · ${item.requires}`)));
}
function renderTerms(result){
 const error=$('terms-error');
 if(!result?.terms){error.hidden=false;error.textContent=result?.error||'조건을 표시하지 않습니다.';$('terms-label').textContent='';$('terms-status').textContent='';$('terms-version').textContent='';return;}
 error.hidden=true;const terms=result.terms;
 $('terms-label').textContent=terms.label;
 $('terms-status').textContent=terms.reason?`${terms.status} · ${terms.reason}`:terms.status;
 $('terms-version').textContent=terms.terms_version||'';
}
function portfolioQuery(next){
 const params=new URLSearchParams({instance_id:next.instance_id,draw_day:$('terms-draw-day').value,as_of_day:$('terms-as-of-day').value});
 const expected=$('terms-settlement-day').value;
 if(expected!=='')params.set('expected_settlement_cash_day',expected);
 return params;
}
async function loadPortfolio(next){
 const decision=next.auth.permissions['projection:read'];
 if(!decision?.allowed)return {error:decision?.reason||`${next.auth.role} 역할은 projection:read 권한이 없습니다.`};
 try{
  const body=await request(`/api/terms/portfolio?${portfolioQuery(next)}`);
  if(body.label!==OVERLAY_LABEL||body.mode!=='SIMULATED_OVERLAY'||body.funds_executed!==false||body.workspace_mutated!==false||body.write_authorized!==false||body.instance_id!==next.instance_id||body.observed_state_digest!==next.state_digest||body.provisional!==true)return {error:'포트폴리오 롤업 응답이 라벨 또는 절단면과 맞지 않습니다. 숫자를 청약으로 표시하지 않습니다.'};
  return {portfolio:body};
 }catch{return {error:'포트폴리오 롤업을 확인하지 못했습니다. 제안 상태는 유지합니다.'};}
}
async function reloadPortfolio(){
 while(refreshInFlight)await refreshDone;
 if(state)renderPortfolio(await loadPortfolio(state));
}
function renderPortfolio(result){
 const error=$('terms-portfolio-error'),rows=$('terms-portfolio-rows');
 if(!result?.portfolio){error.hidden=false;error.textContent=result?.error||'롤업을 표시하지 않습니다.';$('terms-portfolio-label').textContent='';$('terms-portfolio-cap').textContent='';rows.replaceChildren();$('terms-portfolio-totals').textContent='';return;}
 error.hidden=true;const body=result.portfolio;
 $('terms-portfolio-label').textContent=body.reason?`${body.label} · ${body.status} · ${body.reason}`:`${body.label} · ${body.status}`;
 if(body.status==='NOT_BOUND'){$('terms-portfolio-cap').textContent='';rows.replaceChildren();$('terms-portfolio-totals').textContent='';return;}
 const cap=body.cap||{};
 $('terms-portfolio-cap').textContent=cap.status==='BOUND'?`all_in_cost_cap_bps_annual ${cap.all_in_cost_cap_bps_annual} · ${cap.fees_policy} · ${cap.fee_schedule_version}`:'cap NOT_BOUND';
 rows.replaceChildren(...(body.rows||[]).map(row=>{
  const tr=document.createElement('tr');
  if(row.status==='BOUND')for(const value of [row.advance_id,`${row.tier} · ${row.phase}`,`${row.maturity_day} · ${row.term_source}`,row.days_past_maturity,`${number(row.contract_interest_krw)} (${row.contract_exact})`,`${number(row.default_interest_krw)} (${row.default_exact})`,row.annualized_all_in_bps,row.cap_check])tr.append(textElement('td',value));
  else{const cell=textElement('td',`${row.status} · ${row.reason}`);cell.colSpan=7;tr.append(textElement('td',row.advance_id),cell);}
  return tr;
 }));
 const t=body.totals||{};
 $('terms-portfolio-totals').textContent=`평가 ${t.evaluated}/${t.advances} · 계약 ${number(t.contract_interest_krw)} (${t.contract_exact}) · 연체 ${number(t.default_interest_krw)} (${t.default_exact}) · 합계 ${number(t.interest_krw)} (${t.exact}) · cap_check ${t.cap_check} · SIMULATED`;
}
const RISK_LABEL='SIMULATED portfolio risk analytics — read-only, not a credit decision, not an accounting policy';
async function loadRisk(next){
 const decision=next.auth.permissions['projection:read'];
 if(!decision?.allowed)return {error:decision?.reason||`${next.auth.role} 역할은 projection:read 권한이 없습니다.`};
 try{
  const body=await request('/api/risk');
  if(body.label!==RISK_LABEL||body.mode!=='SIMULATED_RISK_ANALYTICS'||body.funds_executed!==false||body.workspace_mutated!==false||body.write_authorized!==false||body.policy_adopted!==false||body.instance_id!==next.instance_id||body.observed_state_digest!==next.state_digest)return {error:'위험 분석 응답이 라벨 또는 절단면과 맞지 않습니다. 숫자를 표시하지 않습니다.'};
  return {risk:body};
 }catch{return {error:'위험 분석을 확인하지 못했습니다. 제안 상태는 유지합니다.'};}
}
function riskRows(id,rows){
 $(id).replaceChildren(...rows.map(cells=>{const tr=document.createElement('tr');for(const value of cells)tr.append(textElement('td',value===null||value===undefined?'—':typeof value==='number'?number(value):String(value)));return tr;}));
}
function renderRisk(result){
 const error=$('risk-error');
 const ids=['risk-tier-rows','risk-maturity-rows','risk-aging-rows','risk-cap-rows','risk-reserve-rows','risk-stress-rows'];
 const notes=['risk-label','risk-summary','risk-concentration','risk-reserve','risk-stress','risk-reconciliation'];
 const clear=()=>{for(const id of ids)$(id).replaceChildren();for(const id of notes)$(id).textContent='';};
 if(!result?.risk){error.hidden=false;error.textContent=result?.error||'위험 분석을 표시하지 않습니다.';clear();return;}
 error.hidden=true;const body=result.risk;clear();
 $('risk-label').textContent=body.reason?`${body.label} · ${body.status} · ${body.reason}`:`${body.label} · ${body.status} · sim_day ${body.sim_day} · ${body.terms_version} · ${body.accounting_policy}`;
 if(body.status==='NOT_BOUND')return;
 $('risk-summary').textContent=`미상환 ${number(body.totals.outstanding_krw)} KRW · 열린 노출 ${body.totals.advances_open}/${body.totals.advances_drawn} · digest ${body.risk_digest}`;
 riskRows('risk-tier-rows',body.by_tier.map(r=>[r.tier,r.advances,r.outstanding_krw,r.share_permille]));
 riskRows('risk-maturity-rows',body.maturity_buckets.rows.map(r=>[r.id,r.advances,r.outstanding_krw]));
 riskRows('risk-aging-rows',body.overdue_aging.rows.map(r=>[r.id,r.advances,r.outstanding_krw]));
 const c=body.concentration;
 $('risk-concentration').textContent=`수익자 집중도 HHI ${c.hhi_permille===null?'—':c.hhi_permille}‰ · ${c.beneficiaries.map(b=>`${b.role} ${b.share_permille}‰`).join(' · ')||'수익자 없음'} · 한도 ${c.caps.status}`;
 riskRows('risk-cap-rows',c.caps.rows.map(r=>[r.cap,r.cap_krw,r.used_krw,r.utilization_permille,r.remaining_krw,r.breached?'초과':'이내']));
 const r=body.reserve;
 $('risk-reserve').textContent=`${r.label} · 요구액 ${r.requirement_krw===null?'—':number(r.requirement_krw)} KRW · 미분류 ${r.unrated_outstanding_krw===null?'—':number(r.unrated_outstanding_krw)} KRW · 기장 안 함`;
 riskRows('risk-reserve-rows',r.rows.map(x=>[x.bucket,x.bps,x.outstanding_krw,x.provision_krw]));
 const s=body.stress;
 $('risk-stress').textContent=`${s.label} · 충격 ${s.shocks_bps.join('/')} bps · 기준 마진콜 ${s.baseline.margin_call_count}건 · 평가 ${s.coverage.assessed}/${s.coverage.drawn_open_advances} · 단조 ${s.monotone?'예':'아니오'}`;
 riskRows('risk-stress-rows',s.rows.map(x=>[x.shock_bps,x.shocked_eligible_face_krw,x.margin_call_count,x.called_outstanding_krw,x.shortfall_krw]));
 const q=body.reconciliation;
 $('risk-reconciliation').textContent=`대사 총계 ${number(q.total_krw)} · 등급 ${number(q.tier_sum)} · 만기 ${number(q.bucket_sum)} · 연체 ${number(q.aging_sum)} · 투영 ${number(q.projection_outstanding_krw)} · ${q.matched?'일치':'불일치'}`;
}
async function loadCaseTerms(){
 const epoch=++termsEpoch;
 const error=$('case-terms-error');
 const selectedCase=state?.cases?.find(item=>item.advance_id===selected);
 if(!selectedCase){$('case-terms-label').textContent='';$('case-terms-facts').replaceChildren();error.hidden=true;return;}
 if(!can('projection:read')){error.hidden=false;error.textContent=permissionReason('projection:read');$('case-terms-label').textContent='';$('case-terms-facts').replaceChildren();return;}
 try{
  const body=await request(`/api/terms/${encodeURIComponent(selectedCase.advance_id)}?${termsQuery()}`,{current:()=>epoch===termsEpoch});
  if(epoch!==termsEpoch)return;
  if(body.label!==OVERLAY_LABEL||body.advance_id!==selectedCase.advance_id||body.funds_executed!==false||body.workspace_mutated!==false||body.write_authorized!==false||body.observed_state_digest!==state.state_digest)throw Error('INVALID_TERMS');
  error.hidden=true;$('case-terms-label').textContent=body.label;paintTermsFacts(body);
 }catch(error){
  if(epoch!==termsEpoch)return;
  $('case-terms-error').hidden=false;$('case-terms-error').textContent=error.knownRejection?`조건 조회 거절: ${error.detail?.error||error.message}`:'조건 오버레이를 표시하지 않습니다. 숫자를 청약으로 읽지 마세요.';$('case-terms-facts').replaceChildren();
 }
}
let setoffEpoch=0;
function paintSetoffLines(lines){
 $('case-setoff-lines').replaceChildren(...(Array.isArray(lines)?lines:[]).map(line=>{
  const tr=document.createElement('tr');
  if(line.counted)tr.className='counted';
  for(const value of [line.payee,line.class===null?'null':`${line.class} ${line.class_id??''}`.trim(),line.beneficiary_mapped?'매핑':'비매핑',number(line.face),number(line.distributed),number(line.cancelled_unpaid),number(line.recovery_due),number(line.outstanding),number(line.eligible_krw)])tr.append(textElement('td',value));
  return tr;
 }));
}
function paintSetoffFacts(body){
 const rows=[];
 const push=(label,value)=>{if(value!==undefined&&value!==null&&value!=='')rows.push([label,String(value)]);};
 push('status',body.status);push('reason',body.reason);push('tier',body.tier);push('principal',body.principal);
 const execution=body.collateral_execution||{};
 if(execution.primary!==undefined){push('primary',execution.primary);push('execution_authority',execution.execution_authority);}
 else push('collateral_execution',execution.reason||execution.status);
 const waterfall=body.recovery_waterfall||{};
 if(waterfall.status==='BOUND')push('recovery_waterfall',waterfall.steps.join(' → '));
 else push('recovery_waterfall',waterfall.reason||waterfall.status);
 const view=body.settlement_view||{};
 if(view.status==='BOUND'){push('claim_id',view.claim_id);push('gate',view.gate);push('beneficiary_role',view.beneficiary_role);push('counterparty_class',view.counterparty_class);push('counterparty_class_id',view.counterparty_class_id);push('recovery_due_excluded',view.recovery_due_excluded);}
 else push('settlement_view',view.reason||view.status);
 const setoff=body.setoff||{};
 if(setoff.status==='BOUND'){for(const key of ['outstanding_exposure','allocated_krw','recovery_due_krw','base_krw','base_reason','setoff_amount','capped_by','route'])push(key,setoff[key]);}
 else push('setoff',setoff.reason||setoff.status);
 const interest=body.interest||{};
 if(interest.status==='BOUND')push('interest_due_krw',interest.interest_due_krw+(interest.default_interest_due_krw?` (+${interest.default_interest_due_krw} 연체)`:''));
 else push('interest',interest.reason||interest.status);
 const split=body.allocation||{};
 if(split.status==='BOUND'){push('order',split.order.join(' → '));for(const key of ['to_default_interest','to_interest','to_principal','unapplied_cash'])push(key,split[key]);}
 else push('allocation',split.reason||split.status);
 push('fsm_repay',body.fsm_repay?`${body.fsm_repay.amount} · sequence ${body.fsm_repay.sequence}`:'null');
 push('close_ready',body.close_ready);push('post_default',body.post_default);
 $('case-setoff-facts').replaceChildren(...rows.flatMap(([label,value])=>[textElement('dt',label),textElement('dd',value)]));
}
async function loadCaseSetoff(){
 const epoch=++setoffEpoch;
 const error=$('case-setoff-error');
 const selectedCase=state?.cases?.find(item=>item.advance_id===selected);
 if(!selectedCase){$('case-setoff-label').textContent='';$('case-setoff-facts').replaceChildren();paintSetoffLines([]);$('case-setoff-body').hidden=true;error.hidden=true;return;}
 if(!can('projection:read')){error.hidden=false;error.textContent=permissionReason('projection:read');$('case-setoff-label').textContent='';$('case-setoff-facts').replaceChildren();paintSetoffLines([]);$('case-setoff-body').hidden=true;return;}
 try{
  const body=await request(`/api/terms/${encodeURIComponent(selectedCase.advance_id)}/setoff?${termsQuery()}`,{current:()=>epoch===setoffEpoch});
  if(epoch!==setoffEpoch)return;
  if(body.label!==OVERLAY_LABEL||body.mode!=='SIMULATED_OVERLAY'||body.advance_id!==selectedCase.advance_id||body.proposal_only!==true||body.applied!==false||body.funds_executed!==false||body.workspace_mutated!==false||body.write_authorized!==false||body.observed_state_digest!==state.state_digest)throw Error('INVALID_SETOFF');
  error.hidden=true;$('case-setoff-label').textContent=body.label;$('case-setoff-body').hidden=false;
  const setoff=body.setoff||{};
  $('case-setoff-summary').textContent=setoff.status==='BOUND'?[body.status,`proposal_only ${body.proposal_only}`,`집행 권한 ${body.execution_authority}`,`setoff_amount ${number(setoff.setoff_amount)} (${setoff.capped_by})`,`근거 ${setoff.base_reason}`,`경로 ${setoff.route}`].join(' · '):[body.status,body.reason,`proposal_only ${body.proposal_only}`].join(' · ');
  paintSetoffLines(body.settlement_view&&body.settlement_view.status==='BOUND'?body.settlement_view.lines:null);
  paintSetoffFacts(body);
 }catch(error){
  if(epoch!==setoffEpoch)return;
  $('case-setoff-error').hidden=false;$('case-setoff-error').textContent=error.knownRejection?`상계 제안 조회 거절: ${error.detail?.error||error.message}`:'상계 제안 견적을 표시하지 않습니다. 숫자를 집행으로 읽지 마세요.';$('case-setoff-facts').replaceChildren();paintSetoffLines([]);$('case-setoff-body').hidden=true;
 }
}
const UNDERWRITE_LABEL='simulated underwriting record — rule checks only, not an approval';
const UW_DAY=/^(0|[1-9]\d{0,5})$/;
const UW_AMOUNT=/^[1-9]\d*$/;
const UW_DIGEST=/^[0-9a-f]{64}$/;
let caseUwEpoch=0,candUwEpoch=0;
function underwriteOk(body,expected){
 if(!body||body.label!==UNDERWRITE_LABEL||body.mode!=='SIMULATED_UNDERWRITING_RECORD'||body.provisional!==true)return false;
 if(body.funds_executed!==false||body.workspace_mutated!==false||body.write_authorized!==false||body.kyc_executed!==false||body.underwriting_executed!==false)return false;
 if(body.instance_id!==state.instance_id||body.observed_state_digest!==state.state_digest)return false;
 if(body.advance_id!==expected.advance_id||body.candidate!==expected.candidate)return false;
 if(body.status==='NOT_BOUND')return typeof body.reason==='string'&&body.checks===undefined;
 if(body.status!=='BOUND'||body.sim_day!==expected.sim_day||(expected.amount!==undefined&&body.amount!==expected.amount))return false;
 if(!Array.isArray(body.checks)||!body.checks.length||typeof body.inputs_digest!=='string'||!UW_DIGEST.test(body.inputs_digest))return false;
 if(!body.checks.every(row=>row&&typeof row.id==='string'&&(typeof row.rule==='string'||row.rule===null)&&(row.outcome==='PASS'||row.outcome==='FAIL')))return false;
 const firstFail=body.checks.find(row=>row.outcome==='FAIL');
 return body.failed_check===(firstFail?firstFail.id:null)&&body.proposal===(firstFail?'DECLINE':'APPROVE');
}
function clearUnderwrite(prefix,message){
 const error=$(`${prefix}-error`);
 $(`${prefix}-label`).textContent='';$(`${prefix}-body`).hidden=true;delete $(`${prefix}-body`).dataset.subject;
 $(`${prefix}-checks`).replaceChildren();$(`${prefix}-facts`).replaceChildren();
 error.hidden=!message;error.textContent=message||'';
}
function paintUnderwrite(prefix,body){
 const bound=body.status==='BOUND';
 $(`${prefix}-error`).hidden=true;$(`${prefix}-body`).hidden=false;$(`${prefix}-body`).dataset.subject=body.advance_id;
 $(`${prefix}-label`).textContent=body.label;
 $(`${prefix}-summary`).textContent=bound?[body.status,`proposal ${body.proposal}`,body.failed_check?`failed ${body.failed_check}`:'failed none',`tier ${body.tier}`,`gate ${body.gate}`].join(' · '):`${body.status} · ${body.reason}`;
 $(`${prefix}-table`).hidden=!bound;
 $(`${prefix}-checks`).replaceChildren(...(bound?body.checks:[]).map(row=>{
  const tr=document.createElement('tr'),head=textElement('td',row.id);
  if(row.rule)head.append(textElement('small',row.rule,'uw-rule'));
  tr.append(head,textElement('td',row.outcome,row.outcome==='FAIL'?'mismatch':''),textElement('td',JSON.stringify(row.detail)));
  return tr;
 }));
 const rows=[];
 const push=(label,value)=>{if(value!==undefined)rows.push([label,value===null?'null':String(value)]);};
 if(bound){
  push('proposal',body.proposal);push('failed_check',body.failed_check);push('tier',body.tier);push('gate',body.gate);push('phase',body.phase);push('amount',body.amount);push('beneficiary_role',body.beneficiary_role);
  push('two_person_required',body.two_person_required);push('decided_by_role',body.decided_by_role);push('sim_day',body.sim_day);
  const base=body.borrowing_base;
  if(base){push('eligible_face',base.eligible_face);push('advance_rate_bps',base.advance_rate_bps);push('base_krw',base.base_krw);}
  else push('borrowing_base',null);
  const caps=body.caps_remaining||{};
  push('single_advance_krw',caps.single_advance_krw);push('beneficiary_aggregate_krw',caps.beneficiary_aggregate_krw);push('portfolio_krw',caps.portfolio_krw);
  push('terms_version',body.terms_version);push('rules_version',body.rules_version);push('inputs_digest',body.inputs_digest);
 }
 push('kyc_executed',body.kyc_executed);push('underwriting_executed',body.underwriting_executed);
 $(`${prefix}-facts`).replaceChildren(...rows.flatMap(([label,value])=>[textElement('dt',label),textElement('dd',value)]));
}
async function runUnderwrite(prefix,isCurrent,advanceId,params,expected){
 try{
  const body=await request(`/api/underwrite/${encodeURIComponent(advanceId)}?${params}`,{current:isCurrent});
  if(!isCurrent())return;
  if(!underwriteOk(body,expected))throw Error('INVALID_UNDERWRITE');
  paintUnderwrite(prefix,body);
 }catch(error){
  if(!isCurrent())return;
  clearUnderwrite(prefix,error.knownRejection?`심사 기록 조회 거절: ${error.detail?.error||error.message}`:'심사 기록을 표시하지 않습니다. 규칙 검사 결과를 승인으로 읽지 마세요.');
 }
}
async function loadCaseUnderwrite(){
 const epoch=++caseUwEpoch;
 const selectedCase=state?.cases?.find(item=>item.advance_id===selected);
 if(!selectedCase){clearUnderwrite('case-uw','');return;}
 if($('case-uw-body').dataset.subject!==selectedCase.advance_id)clearUnderwrite('case-uw','');
 if(!can('projection:read')){clearUnderwrite('case-uw',permissionReason('projection:read'));return;}
 const day=$('underwrite-sim-day').value;
 if(!UW_DAY.test(day)){clearUnderwrite('case-uw','가정 심사일은 0부터 999999 사이의 정수여야 합니다.');return;}
 const params=new URLSearchParams({instance_id:state.instance_id,sim_day:day});
 await runUnderwrite('case-uw',()=>epoch===caseUwEpoch,selectedCase.advance_id,params,{advance_id:selectedCase.advance_id,candidate:false,sim_day:Number(day)});
}
async function loadCandidateUnderwrite(){
 const epoch=++candUwEpoch;
 if(!state)return;
 if(!can('projection:read')){clearUnderwrite('cand-uw',permissionReason('projection:read'));return;}
 const fixture=$('uw-fixture').value,amount=$('uw-amount').value,day=$('uw-sim-day').value;
 if(!UW_AMOUNT.test(amount)||Number(amount)>1e12){clearUnderwrite('cand-uw','가정 금액은 1부터 10¹² 사이의 정수여야 합니다.');return;}
 if(!UW_DAY.test(day)){clearUnderwrite('cand-uw','가정 심사일은 0부터 999999 사이의 정수여야 합니다.');return;}
 const params=new URLSearchParams({instance_id:state.instance_id,sim_day:day,amount});
 await runUnderwrite('cand-uw',()=>epoch===candUwEpoch,fixture,params,{advance_id:fixture,candidate:true,sim_day:Number(day),amount:Number(amount)});
}
const casePattern=/^sim-[a-zA-Z0-9-]{1,60}$/;
function caseFromUrl(){const raw=new URLSearchParams(location.search).get('case');return typeof raw==='string'&&casePattern.test(raw)?raw:null;}
function syncCaseUrl(id){const params=new URLSearchParams(location.search);params.delete('case');const rest=params.toString();const query=[id?`case=${encodeURIComponent(id)}`:null,rest||null].filter(Boolean).join('&');const next=location.pathname+(query?`?${query}`:'')+location.hash;if(next!==location.pathname+location.search+location.hash)history.replaceState(null,'',next);}
function resolveSelection(){const raw=new URLSearchParams(location.search).get('case');const urlCase=caseFromUrl();const known=!!urlCase&&state.cases.some(c=>c.advance_id===urlCase);if(known)selected=urlCase;else if(!selected||!state.cases.some(c=>c.advance_id===selected))selected=state.cases[0]?.advance_id;if(raw!==null&&!known)syncCaseUrl(null);}
let reconcileCase;
function textElement(tag,text,className){const el=document.createElement(tag);el.textContent=text;if(className)el.className=className;return el;}
function paintStorage(){const ws=state.workspace,label=$('storage-label'),note=$('storage-note');if(!label||!note)return;if(ws.kind==='LOCAL_FILE_WORKSPACE'&&ws.status==='ACTIVE'){label.textContent='로컬 파일 작업공간';note.textContent='개발용 파일 · stage5 내구 거래 아님';}else if(ws.kind==='LOCAL_FILE_WORKSPACE'){label.textContent='파일 작업공간 사용 불가';note.textContent=`${ws.status} · 빈 상태로 덮어쓰지 않음 · 쓰기 차단`;}else{label.textContent='프로세스 메모리';note.textContent='서버 재시작 시 상태 초기화';}}
function render(){
 paintStorage();
 if(reconcileCase!==selected){$('reconcile-result').textContent='';reconcileCase=selected;}
 const capacity=diagCounts(state,['operation_count','operation_capacity'])?`${state.operation_count}/${state.operation_capacity}`:'unavailable';
 $('session').textContent=`SESSION ${state.instance_id.slice(0,8)} · ${capacity}`;
 $('source').textContent=`Protocol ${state.source_commit.slice(0,12)}`;
 $('active-count').textContent=number(state.cases.filter(c=>!c.terminal).length);
 $('exposure').textContent=number(state.cases.reduce((sum,c)=>sum+BigInt(c.outstanding_exposure),0n));
 $('repaid').textContent=number(state.cases.reduce((sum,c)=>sum+BigInt(c.repaid_exposure),0n));
 $('cases').replaceChildren();
 for(const item of state.cases){const row=document.createElement('tr');row.append(textElement('td',item.advance_id.slice(0,14)),textElement('td',phaseNames[item.phase]),textElement('td',number(item.outstanding_exposure)),textElement('td',number(item.reserved_open)));const gateCell=textElement('td',item.settlement_gate,'gate');gateCell.title=item.settlement_gate;gateCell.setAttribute('aria-label',item.settlement_gate);row.append(gateCell);const cell=document.createElement('td');const button=textElement('button',selected===item.advance_id?'선택됨':'열기');button.type='button';button.setAttribute('aria-label',`${item.advance_id} 열기`);button.onclick=()=>{selected=item.advance_id;syncCaseUrl(item.advance_id);render();void loadCaseTerms();void loadCaseSetoff();void loadCaseUnderwrite();};cell.append(button);row.append(cell);$('cases').append(row);}
 const c=state.cases.find(item=>item.advance_id===selected);$('empty').hidden=!!c;$('detail').hidden=!c;
 if(!c)$('advanced').hidden=true;
 if(c){$('preview-result').textContent='현재 근거로 확인하며 실제 제안과 예약은 바꾸지 않습니다.';$('case-title').textContent=c.advance_id;$('phase').textContent=`${phaseNames[c.phase]} · ${c.phase}`;
 const phaseIndex={OFFERED:0,APPROVED:1,DRAWN:c.outstanding_exposure===0?3:2,CLOSED:4}[c.phase];document.querySelectorAll('.lifecycle li').forEach((li,i)=>li.classList.toggle('current',i===phaseIndex));
 const facts=[['제안 금액',number(c.amount)],['원 청구 액면',number(c.open_face)],['공유 예약 액면',number(c.reserved_open)],['미예약 액면',number(c.residual_unreserved)],['확인 현금 (목 조회)',number(c.confirmed_cash_on_face)],['회수 의무 (목 조회)',number(c.recovery_due_on_face)],['남은 모의 노출',number(c.outstanding_exposure)],['상환 메모 합계',number(c.repaid_exposure)],['정산 게이트',c.settlement_gate]];
 if(c.phase==='DEFAULTED')facts.push(['미회수 모의 노출(합성)',number(c.outstanding_exposure)],['미이행 사유(합성)',c.default_reason??'']);
 $('facts').replaceChildren(...facts.flatMap(([label,value])=>[textElement('dt',label),textElement('dd',value)]));
 let actions=[];let help='종결 상태입니다. 변경은 잠겼으며 저널 재생 검증은 가능합니다.';
 if(c.phase==='OFFERED'){actions=['approve','reject','cancel'];help='모의 승인은 단계만 변경합니다. 신용심사·KYC 또는 자금 공급이 아닙니다.';}
 if(c.phase==='APPROVED'){actions=['cancel'];if(!c.settlement_id){actions.unshift('bind_settlement');help='이 화면의 여정은 정산 근거를 먼저 연결합니다. API의 별도 UNBOUND 모형과 구분합니다.';}else{actions.unshift('draw');help='연결된 목 정산이 COMMITTED일 때만 노출 기록을 허용합니다. 다른 제안이 같은 액면을 예약했다면 거절될 수 있습니다.';}}
 if(c.phase==='DRAWN'){actions=c.outstanding_exposure===0?['close']:['default'];help=c.outstanding_exposure===0?'상환 메모가 노출 전액에 도달했습니다. 종결하면 예약 액면이 해제됩니다.':'상환 메모는 노출만 줄입니다. 미이행 종결은 남은 노출과 예약을 유지합니다.';}
 if(c.phase==='DEFAULTED')help='합성 미이행 메모입니다. 남은 모의 노출과 예약 액면을 유지합니다. 손실 확정·회수 우선순위·이자·비용은 정의되지 않았습니다.';
 $('advanced').hidden=!(c.phase==='APPROVED'&&!c.settlement_id);
 actions.push('reconcile');$('next-help').textContent=help;$('actions').replaceChildren(...actions.map(op=>{const b=textElement('button',actionNames[op]);b.type='button';b.dataset.op=op;b.onclick=()=>command(op,c.advance_id,{});return b;}));
 $('repay-form').hidden=c.phase!=='DRAWN'||c.outstanding_exposure===0;$('repay-amount').max=String(c.outstanding_exposure);const draftKey=`${state.instance_id}:${c.advance_id}:${c.phase}:${c.next_repayment_sequence}:${c.outstanding_exposure}`;
 if(repaymentDraftKey!==draftKey){$('repay-amount').value=String(c.outstanding_exposure);repaymentDraftKey=draftKey;}
 $('settlement-view').textContent=JSON.stringify(state.fixtures[c.claim_id],null,2);$('case-json').textContent=JSON.stringify(c,null,2);
 }
 fence();
}
function showReceipt(receipt){if(receipt.outcome==='REJECTED')notice(`${errors[receipt.error]||'명령이 거절됐습니다.'} (${receipt.error})`,true);else if(receipt.result?.applied==='reconcile'){notice('저널 재생이 현재 상태와 일치합니다. 은행 대사·내구 복구 검증은 아닙니다.');$('reconcile-result').textContent=`재생 일치 · 항목 ${receipt.result.entry_count} · UNKNOWN을 해소하지 않습니다.`;}else notice('모의 기록을 반영했습니다. 실제 자금·티켓 소유권은 바뀌지 않습니다.');}
function validateDefaultEvidence(receipt,body,credit){
 const {approvals=[]}=body;
 if(credit.phase!=='DEFAULTED'||!Array.isArray(approvals)||approvals.length>16||
    !approvals.every(a=>a&&Object.keys(a).length===1&&typeof a.approver_label==='string'&&RECOVERY_LABEL.test(a.approver_label)))throw Error('INVALID_RECEIPT');
 // Pre-overlay defaults can lack evidence. Only the recovery view establishes a day anchor.
 if(!Object.hasOwn(receipt,'approvals')&&!approvals.length)return;
 const canonical=[...new Set(approvals.map(a=>a.approver_label))].sort().map(approver_label=>({approver_label}));
 const authority=receipt.recovery_authority;
 if(!sameRecoveryValue(receipt.approvals,canonical)||!authority||
    !sameRecoveryValue(Object.keys(authority).sort(),['policy_digest','principal_krw','two_person_threshold_krw']))throw Error('INVALID_RECEIPT');
 const {principal_krw:principal,two_person_threshold_krw:threshold,policy_digest:digest}=authority;
 if(!Number.isSafeInteger(principal)||principal<0||principal!==credit.outstanding_exposure||
    !Number.isSafeInteger(threshold)||threshold<=0||(principal>threshold&&canonical.length<2)||
    typeof digest!=='string'||!/^[0-9a-f]{64}$/.test(digest))throw Error('INVALID_RECEIPT');
}
function validateReceipt(receipt,body){
 const accepted=receipt?.outcome==='ACCEPTED';
 const fields=['operation_id','instance_id','provenance','funds_executed','economic_finality_claimed','transport_duplicate','role','role_provenance','outcome',accepted?'result':'error'];
 if(accepted&&body.op==='default'&&Object.hasOwn(receipt,'approvals'))fields.push('approvals','recovery_authority');
 const labeled=syntheticRoles.includes(receipt?.role)&&receipt?.role_provenance==='SYNTHETIC_LOCAL_ROLE';
 const historical=receipt?.role==='UNLABELED'&&receipt?.role_provenance==='UNLABELED';
 if(!receipt||!sameRecoveryValue(Object.keys(receipt).sort(),fields.sort())||receipt.operation_id!==body.operation_id||receipt.instance_id!==body.instance_id||receipt.provenance!=='MOCK_CREDIT_F04_ONLY'||receipt.funds_executed!==false||receipt.economic_finality_claimed!==false||typeof receipt.transport_duplicate!=='boolean'||!['ACCEPTED','REJECTED'].includes(receipt.outcome)||!(labeled||historical))throw Error('INVALID_RECEIPT');
 if(!accepted){if(typeof receipt.error!=='string'||!receipt.error)throw Error('INVALID_RECEIPT');return;}
 const r=receipt.result,c=r?.credit;
 if(!r||r.provenance!=='MOCK_CREDIT_F04_ONLY'||r.applied!==body.op||r.lifecycle_authority!=='IN_MEMORY_FSM'||!c||c.advance_id!==body.advance_id||c.provenance!=='MOCK_CREDIT_F04_ONLY'||!Object.hasOwn(phaseNames,c.phase))throw Error('INVALID_RECEIPT');
 if(Object.hasOwn(c,'lifecycle_authority')&&c.lifecycle_authority!=='IN_MEMORY_FSM')throw Error('INVALID_RECEIPT');
 for(const row of [r,c]){
  if(Object.hasOwn(row,'exposure_ledger')&&row.exposure_ledger!=='MOCK_EXPOSURE')throw Error('INVALID_RECEIPT');
  if(Object.hasOwn(row,'external_credit')&&row.external_credit!=='UNSUPPORTED')throw Error('INVALID_RECEIPT');
  if(Object.hasOwn(row,'effects_executed')&&row.effects_executed!==false)throw Error('INVALID_RECEIPT');
 }
 for(const flag of ['funds_executed','economic_finality_claimed','bank_debit_observed','repayment_observed','interest_defined','underwriting_executed','kyc_executed'])if(r[flag]!==false||c[flag]!==false)throw Error('INVALID_RECEIPT');
 for(const flag of ['ownership_mutated','ticket_ownership_authoritative','durable','license_granted','regulated_product',
  'collateral_perfected','priority_bound','disposal_controlled','revenue_assigned','admission_granted','legal_debtor_bound',
  'external_pledge_complete'])if(c[flag]!==false||(Object.hasOwn(r,flag)&&r[flag]!==false))throw Error('INVALID_RECEIPT');
 if(body.op==='default')validateDefaultEvidence(receipt,body,c);
 if(body.op==='reconcile'&&(r.matched!==true||typeof r.state_digest!=='string'||!Number.isSafeInteger(r.entry_count)))throw Error('INVALID_RECEIPT');
}

async function refreshAfterOutcome(){
 const outcome=$('notice').textContent;
 try{await refresh();}catch{notice(`${outcome} 현재 상태를 조회하지 못했습니다.`,true);}
}

async function writeFenced(path,makeBody,validate,applied){
 busy=true;fence();
 try{await navigator.locks.request('kix-capital-writer',{ifAvailable:true},async lock=>{
 if(!lock){notice('다른 탭의 명령이 진행 중입니다. 결과를 확인한 후 계속하세요.',true);return;}
 readPending();if(pending||writesBlocked()){fence();return;}
 let body;try{body=makeBody();}catch{notice('미리보기가 바뀌었습니다. 새로고침 후 다시 미리보기하세요.',true);return;}
 try{savePending(body);fence();const receipt=await request(path,{method:'POST',headers:{'Content-Type':'application/json','X-Capital-Token':state.local_token},body:JSON.stringify(body)});validate(receipt,body);savePending(null);applied(receipt,body);}
 catch(error){if(error.knownRejection){try{savePending(null);}catch{}notice(`요청 거절: ${errors[error.message]||error.message}`,true);}else notice('요청 결과 UNKNOWN. 자동 재시도하지 않습니다. 원 요청 결과를 조회하세요.',true);}
 finally{await refreshAfterOutcome();}
 });}finally{if(!refreshInFlight)busy=false;fence();}
}
async function command(op,advance_id,args){
 if(busy||pending||writesBlocked()||!state)return;
 if(!can('command:'+op)){notice(`역할 경계: ${permissionReason('command:'+op)}`,true);return;}
 if(!navigator.locks){storageBlocked=true;fence();notice('안전한 탭 간 명령 잠금을 지원하는 브라우저가 필요합니다.',true);return;}
 await writeFenced('/api/commands',()=>({instance_id:state.instance_id,operation_id:crypto.randomUUID(),op,advance_id,args}),validateReceipt,(receipt)=>{selected=advance_id;syncCaseUrl(advance_id);showReceipt(receipt);});
}
// DESK BEGIN
const MEMO_LABEL='SIMULATED memo ledger — not a payment, not a receivable, not an F04 journal entry';
const DESK_DAYS=/^[1-9]\d{0,5}$/;
let deskData=null,deskExtra={},deskEpoch=0,diagUnavailable=null;
function deskOpen(){return location.hash==='#desk';}
function applyDeskVisibility(){const open=deskOpen();document.body.classList.toggle('desk-open',open);$('desk').hidden=!open;}
function resetDeskView(){
 $('desk-body').hidden=true;
 $('desk-forbidden').hidden=true;
 $('desk-error').hidden=false;
 $('desk-error').textContent='운영 데스크를 불러오는 중입니다.';
 deskData=null;deskExtra={};
 paintDeskDiag();
}
function overlayOk(body,next){return !!body&&body.mode==='SIMULATED_OVERLAY'&&body.label===MEMO_LABEL&&body.funds_executed===false&&body.workspace_mutated===false&&body.write_authorized===false&&body.f04_journal_written===false&&body.instance_id===next.instance_id&&body.observed_state_digest===next.state_digest&&Number.isSafeInteger(body.sim_day)&&Array.isArray(body.advances)&&!!body.margin;}
function healthOk(body){return !!body&&body.mode==='LOCAL_OBSERVABILITY'&&(body.status==='ok'||body.status==='degraded')&&diagCount(body.uptime_seconds)&&typeof body.workspace_status==='string';}
const diagCount=value=>Number.isSafeInteger(value)&&value>=0;
const diagRecord=value=>value!==null&&typeof value==='object'&&!Array.isArray(value);
const diagCounts=(row,keys)=>diagRecord(row)&&keys.every(key=>diagCount(row[key]));
function metricsOk(body,next){
 if(!body||body.mode!=='LOCAL_OBSERVABILITY'||body.label!=='SIMULATED'||body.instance_id!==next.instance_id||
    !diagCount(body.uptime_seconds)||body.funds_executed!==false||body.external_exporters!=='NOT_BOUND'||
    body.tracing!=='NOT_BOUND'||body.alerting!=='NOT_BOUND'||body.network_sinks!=='NOT_BOUND'||
    typeof body.workspace?.kind!=='string'||typeof body.workspace.status!=='string'||!diagRecord(body.counters))return false;
 const {commands,event_log,operation_lookups,rejections,http_requests}=body.counters;
 const rowsOk=(rows,keys)=>diagRecord(rows)&&Object.hasOwn(rows,'other')&&Object.values(rows).every(row=>diagCounts(row,keys));
 return rowsOk(commands,['ACCEPTED','REJECTED'])&&rowsOk(http_requests,['2xx','4xx','5xx'])&&
  diagCounts(operation_lookups,['KNOWN','UNKNOWN'])&&diagRecord(rejections)&&Object.values(rejections).every(diagCount)&&
  diagCounts(event_log,['written','errors','dropped','max_bytes'])&&typeof event_log.enabled==='boolean';
}
const capacityLabel='DEMO_BOUND_NOT_FINANCIAL_LIMIT_NOT_STAGE5_CAPACITY';
const capacityGroups=['entries','decision_records','agent_proposals'];
const capacityBounds=['entry_max_bytes','sim_day_max','max_step_days','envelope_max_bytes'];
function overlayCapacityOk(cap){
 return cap?.label===capacityLabel&&diagCounts(cap,capacityBounds)&&capacityGroups.every(key=>diagCounts(cap[key],['current','max']));
}
async function loadDeskDiagnostics(next,current){
 const diag={instance_id:next.instance_id};
 const healthDecision=next.auth.permissions['health:read'];
 if(!healthDecision?.allowed)diag.healthError=healthDecision?.reason||`${next.auth.role} 역할은 health:read 권한이 없습니다.`;
 else{try{const body=await request('/api/health');if(healthOk(body))diag.health=body;else diag.healthError='건강 응답이 LOCAL_OBSERVABILITY 모양과 맞지 않습니다. 표시하지 않습니다.';}catch{diag.healthError='건강 상태를 확인하지 못했습니다.';}}
 if(!current())return null;
 const metricsDecision=next.auth.permissions['metrics:read'];
 if(!metricsDecision?.allowed)diag.metricsError=metricsDecision?.reason||`${next.auth.role} 역할은 metrics:read 권한이 없습니다.`;
 else{try{const body=await request('/api/metrics');if(metricsOk(body,next))diag.metrics=body;else diag.metricsError='진단 응답이 LOCAL_OBSERVABILITY 모양과 맞지 않습니다. 카운터를 표시하지 않습니다.';}catch{diag.metricsError='진단 카운터를 확인하지 못했습니다.';}}
 return diag;
}
const CASH_BUCKETS=['0-7','8-30','31-60','61-90','91+'];
const CASH_STREAMS=['SETTLEMENT_CASH_IN','PRINCIPAL','CONTRACT_INTEREST'];
const digestOk=value=>typeof value==='string'&&/^[a-f0-9]{64}$/.test(value);
function snapshotOk(body,next){
 if(!body||body.format!=='KIX_CAPITAL_PORTFOLIO_SNAPSHOT_V1'||body.label!=='SIMULATED'||body.instance_id!==next.instance_id||body.authenticated_source_cut!=='NOT_BOUND'||body.funds_executed!==false||body.workspace_mutated!==false||body.write_authorized!==false||!body.cut||!body.assumptions||!body.completeness?.sections||!Array.isArray(body.completeness.reasons))return false;
 return digestOk(body.snapshot_digest)&&body.cut.state_digest===next.state_digest&&Number.isSafeInteger(body.cut.sim_day)&&body.cut.sim_day>=0&&digestOk(body.cut.overlay_state_digest);
}
function snapshotComponentsOk(body){
 const f=body.forecast,c=body.covenants,r=body.risk;
 const int=value=>Number.isSafeInteger(value)&&value>=0;
 const legValid=leg=>leg&&typeof leg.exact==='string'&&/^[0-9]+\/[1-9][0-9]*$/.test(leg.exact)&&typeof leg.assumption==='string'&&(
  leg.bucket===null?leg.day===null&&leg.status==='EXPECTED_DAY_NOT_PROVIDED'&&leg.kind==='SETTLEMENT_CASH_IN':
   CASH_BUCKETS.includes(leg.bucket)&&int(leg.day)&&leg.status==='SCHEDULED');
 const advanceValid=row=>{
  if(!row||typeof row.advance_id!=='string'||typeof row.phase!=='string')return false;
  if(row.status==='NOT_APPLICABLE')return typeof row.reason==='string'&&!Object.hasOwn(row,'legs');
  return row.status==='BOUND'&&typeof row.tier==='string'&&int(row.draw_day)&&int(row.maturity_day)&&int(row.principal_krw)&&
   Array.isArray(row.legs)&&row.legs.length===3&&row.legs.every(legValid)&&CASH_STREAMS.every(kind=>row.legs.filter(leg=>leg.kind===kind).length===1);
 };
 const reason=value=>value&&typeof value.code==='string'&&['WATCH','BREACH'].includes(value.severity)&&typeof value.detail==='string';
 const covenant=row=>row&&typeof row.advance_id==='string'&&typeof row.phase==='string'&&int(row.maturity_day)&&['CLEAR','WATCH','BREACH'].includes(row.status)&&Array.isArray(row.reasons)&&row.reasons.every(reason)&&row.applied===false&&row.enforced===false;
 if(body.complete!==true||body.status!=='COMPLETE'||body.completeness.reasons.length||['terms_rollup','risk','covenants','forecast'].some(name=>body.completeness.sections[name]!=='AVAILABLE'||!body[name]))return false;
 if(!f||f.mode!=='SIMULATED_CASH_FORECAST'||f.status!=='BOUND'||f.sim_day!==body.cut.sim_day||f.policy_adopted!==false||f.accounting_policy!=='SYNTHETIC_UNADOPTED'||!Array.isArray(f.assumptions)||!f.assumptions.every(value=>typeof value==='string')||!Array.isArray(f.advances)||f.buckets?.rows?.map(row=>row.id).join(',')!==CASH_BUCKETS.join(','))return false;
 if(!f.advances.every(advanceValid))return false;
 if(!c||c.mode!=='SIMULATED_COVENANT_WATCH'||c.status!=='BOUND'||c.sim_day!==body.cut.sim_day||c.enforced!==false||c.policy_adopted!==false||c.accounting_policy!=='SYNTHETIC_UNADOPTED'||!Array.isArray(c.advances)||!c.advances.every(covenant)||!Array.isArray(c.watch_list)||!c.watch_list.every(row=>covenant(row)&&row.status!=='CLEAR'&&c.advances.some(advance=>advance.advance_id===row.advance_id&&advance.status===row.status))||!c.advances.filter(row=>row.status!=='CLEAR').every(row=>c.watch_list.some(watch=>watch.advance_id===row.advance_id))||c.reserve?.coverage!=='NOT_BOUND'||c.reserve?.funding_source!=='NOT_BOUND'||c.reserve?.applied!==false||typeof c.reserve.coverage_reason!=='string')return false;
 if(!r||r.mode!=='SIMULATED_RISK_ANALYTICS'||r.label!==RISK_LABEL||r.status!=='BOUND'||r.sim_day!==body.cut.sim_day||r.policy_adopted!==false||r.accounting_policy!=='SYNTHETIC_UNADOPTED'||!int(r.totals?.outstanding_krw)||!int(r.totals?.advances_open)||!int(r.totals?.advances_drawn)||!int(r.reserve?.requirement_krw)||!r.concentration||!(r.concentration.hhi_permille===null||int(r.concentration.hhi_permille))||!Array.isArray(r.stress?.rows)||!r.stress.rows.every(row=>int(row.shortfall_krw)&&int(row.shock_bps)))return false;
 if(!f.advances.every(row=>c.advances.some(covenant=>covenant.advance_id===row.advance_id&&covenant.phase===row.phase&&(row.status==='NOT_APPLICABLE'||covenant.maturity_day===row.maturity_day)))||!c.advances.every(row=>f.advances.some(advance=>advance.advance_id===row.advance_id)))return false;
 return f.reconciliation?.matched===true&&c.reconciliation?.matched===true&&r.reconciliation?.matched===true;
}
async function loadDesk(next,evidence,reconciliation,current){
 const diag=await loadDeskDiagnostics(next,current);
 if(!current())return null;
 const decision=next.auth.permissions['projection:read'];
 if(!decision?.allowed)return {forbidden:decision?.reason||`${next.auth.role} 역할은 projection:read 권한이 없습니다.`,diag};
 const view={audit:{evidence,reconciliation},diag};
 try{
  const body=await request(`/api/portfolio/snapshot?instance_id=${encodeURIComponent(next.instance_id)}`);
  if(!current())return null;
  if(!snapshotOk(body,next))view.snapshotError=`INCOMPLETE · incompatible or malformed snapshot · ${JSON.stringify(body?.completeness||{})}`;
  else{
   view.snapshot=body;
   if(snapshotComponentsOk(body)){view.cashflow=body;view.covenants=body.covenants;view.risk={risk:body.risk};}
   else view.snapshotError=`INCOMPLETE · incompatible or unavailable snapshot sections · ${JSON.stringify(body.completeness)} · NOT_BOUND sections are unavailable`;
  }
 }catch{if(!current())return null;view.snapshotError='INCOMPLETE · portfolio snapshot unavailable';}
 try{
  const body=await request('/api/overlay');if(!current())return null;
  const valid=overlayOk(body,next);
  if(valid)diag.overlayCapacity=body.capacity;
  if(view.cashflow&&valid&&body.sim_day===view.cashflow.cut.sim_day&&body.overlay_state_digest===view.cashflow.cut.overlay_state_digest)view.overlay=body;
  if(valid){
   const cut=view.snapshot?.cut;
   // Recovery uses the overlay directly, including disposable books without a portfolio cut.
   if(!cut||(body.sim_day===cut.sim_day&&body.overlay_state_digest===cut.overlay_state_digest))view.recoveryOverlay=body;
  }
  if(!view.overlay)view.overlayError='INCOMPLETE · overlay cut does not match portfolio snapshot; sim_day와 이자를 결합하지 않습니다.';
 }catch{if(!current())return null;view.overlayError='오버레이 시계를 확인하지 못했습니다. 제안 상태는 유지합니다.';}
 const exportDecision=next.auth.permissions['export:read'];
 if(!exportDecision?.allowed)view.timelineError=exportDecision?.reason||`${next.auth.role} 역할은 export:read 권한이 없습니다.`;
 else{try{const body=await request('/api/export/manifest');if(!current())return null;if(manifestValid(body,next))view.manifest=body;else view.timelineError='타임라인 원본 응답이 현재 절단면과 맞지 않습니다. 타임라인을 표시하지 않습니다.';}catch{if(!current())return null;view.timelineError='타임라인 원본을 확인하지 못했습니다. 제안 상태는 유지합니다.';}}
 return view;
}
function cashCaseLink(id){
 const link=textElement('a',id);link.href=`?case=${encodeURIComponent(id)}#desk`;
 const snapshot=deskData.cashflow;
 link.onclick=event=>{event.preventDefault();if(!deskOpen()||deskData?.cashflow!==snapshot)return;selected=id;syncCaseUrl(id);render();renderDesk();void loadDeskCase();$('desk-cash-detail').focus();};
 return link;
}
function cashReasons(rows){
 return rows.map(reason=>textElement('li',`${reason.code} · ${reason.severity} · ${reason.detail} · facts=${JSON.stringify(Object.fromEntries(Object.entries(reason).filter(([key])=>!['code','severity','detail'].includes(key))))}`));
}
function cashLegRows(rows){
 return rows.map(({advance,leg})=>{
  const tr=document.createElement('tr');tr.dataset.advance=advance.advance_id;tr.dataset.stream=leg.kind;
  const id=document.createElement('td');id.append(cashCaseLink(advance.advance_id));tr.append(id);
  for(const value of [leg.kind,leg.day??'EXPECTED_DAY_NOT_PROVIDED',`${leg.exact} KRW (exact fraction)`,leg.status,leg.assumption])tr.append(textElement('td',value));
  return tr;
 });
}
function cashTable(rows,caption){
 const table=document.createElement('table');table.append(textElement('caption',caption));
 const head=document.createElement('thead'),header=document.createElement('tr');
 for(const value of ['사례','Stream','sim_day','Exact KRW fraction','상태','서버 가정']){const th=textElement('th',value);th.scope='col';header.append(th);}
 head.append(header);const body=document.createElement('tbody');body.append(...cashLegRows(rows));table.append(head,body);return table;
}
function paintCashflow(){
 for(const id of ['desk-cash-buckets','desk-cash-unscheduled','desk-cash-inapplicable','desk-cash-watch','desk-cash-detail-body'])$(id).replaceChildren();
 $('desk-cash-assumptions').textContent='';$('desk-cash-reserve').textContent='';
 const snapshot=deskData?.cashflow,diagnostic=deskData?.snapshot;
 $('desk-cash-status').textContent=deskData?.snapshotError||'SIMULATED · COMPLETE · advisory only · enforced=false';
 $('desk-cash-cut').textContent=diagnostic?`sim_day ${diagnostic.cut.sim_day} · snapshot_digest ${diagnostic.snapshot_digest} · state_digest ${diagnostic.cut.state_digest} · authenticated_source_cut NOT_BOUND`:'';
 if(!snapshot)return;
 const forecast=snapshot.forecast,covenants=snapshot.covenants;
 $('desk-cash-assumptions').textContent=`snapshot assumptions=${JSON.stringify(snapshot.assumptions)} · forecast assumptions=${JSON.stringify(forecast.assumptions)}`;
 const legs=forecast.advances.filter(advance=>advance.status==='BOUND').flatMap(advance=>advance.legs.map(leg=>({advance,leg})));
 $('desk-cash-buckets').replaceChildren(...forecast.buckets.rows.map(bucket=>{
  const section=document.createElement('section');section.dataset.bucket=bucket.id;section.append(textElement('h4',`Bucket ${bucket.id}`));
  for(const stream of CASH_STREAMS){section.append(textElement('h5',stream));const rows=legs.filter(row=>row.leg.bucket===bucket.id&&row.leg.kind===stream);if(rows.length)section.append(cashTable(rows,`${bucket.id} · ${stream}`));else section.append(textElement('p','해당 leg 없음 (합계 아님)'));}
  return section;
 }));
 $('desk-cash-unscheduled').append(cashTable(legs.filter(row=>row.leg.bucket===null),'EXPECTED_DAY_NOT_PROVIDED · 날짜 미제공 (합계 제외)'));
 $('desk-cash-inapplicable').replaceChildren(...forecast.advances.filter(row=>row.status==='NOT_APPLICABLE').map(row=>{const li=document.createElement('li');li.append(cashCaseLink(row.advance_id),textElement('span',` · ${row.phase} · ${row.status} · ${row.reason}`));return li;}));
 $('desk-cash-reserve').textContent=`reserve coverage=${covenants.reserve.coverage} · funding_source=${covenants.reserve.funding_source} · ${covenants.reserve.coverage_reason} · applied=${covenants.reserve.applied} · enforced=${covenants.enforced}`;
 $('desk-cash-watch').replaceChildren(...covenants.watch_list.map(row=>{const li=document.createElement('li');li.append(cashCaseLink(row.advance_id),textElement('span',` · ${row.status}`));const reasons=document.createElement('ul');reasons.append(...cashReasons(row.reasons));li.append(reasons);return li;}));
 if(!covenants.watch_list.length)$('desk-cash-watch').append(textElement('li','서버 watch_list 비어 있음'));
 const row=forecast.advances.find(advance=>advance.advance_id===selected),covenant=covenants.advances.find(advance=>advance.advance_id===selected);
 const detail=$('desk-cash-detail-body');
 if(!row){detail.append(textElement('p',`${selected||'선택 없음'} · snapshot forecast에 기록된 drawn advance 없음`));return;}
 detail.append(textElement('p',`${row.advance_id} · phase=${row.phase} · status=${row.status}${row.reason?` · ${row.reason}`:''}`));
 if(row.status==='BOUND')detail.append(textElement('p',`tier=${row.tier} · draw_day=${row.draw_day} · maturity_day=${row.maturity_day} · principal_krw=${row.principal_krw}`),cashTable(row.legs.map(leg=>({advance:row,leg})),'선택 사례 · 서버 일정'));
 if(covenant){detail.append(textElement('p',`covenant=${covenant.status} · maturity_day=${covenant.maturity_day} · applied=${covenant.applied} · enforced=${covenant.enforced}`));const reasons=document.createElement('ul');reasons.append(...cashReasons(covenant.reasons));detail.append(reasons);}
}
function validateExtension(receipt,body){
 const p=receipt?.entry;
 if(receipt?.operation_id!==body.operation_id||receipt.op!=='extend_maturity'||receipt.outcome!=='APPLIED'||
    receipt.advance_ref!==body.advance_ref||receipt.at_sim_day!==body.at_sim_day||receipt.extension_days!==body.extension_days||
    receipt.maturity_extended!==true||p?.advance_id!==body.advance_ref||p.label!=='SIMULATED'||p.fee_krw!==0||
    p.new_maturity_sim_day!==receipt.maturity_day||p.extension_days!==body.extension_days||
    p.original_maturity_sim_day+p.extension_days!==receipt.maturity_day||p.authority?.role!=='HUMAN_OPERATOR'||
    !sameRecoveryValue(p.authority.approvals,body.approvals)||p.authority.proposal_id!==body.proposal_id)throw Error('UNKNOWN');
}
function validateOverlayReceipt(receipt,body){
 if(body.op==='extend_maturity'){
  validateExtension(receipt,body);
  if(receipt.instance_id!==body.instance_id||receipt.role!=='organizer'||receipt.label!==MEMO_LABEL||
     receipt.f04_journal_written!==false||receipt.funds_executed!==false||receipt.economic_finality_claimed!==false||
     receipt.role_provenance!=='SYNTHETIC_LOCAL_ROLE'||typeof receipt.transport_duplicate!=='boolean')throw Error('INVALID_RECEIPT');
  return;
 }
 if(['post_recovery','post_writeoff'].includes(body.op)){validateRecoveryReceipt(receipt,body,true);return;}
 const labeled=syntheticRoles.includes(receipt?.role)&&receipt?.role_provenance==='SYNTHETIC_LOCAL_ROLE';
 if(!receipt||receipt.operation_id!==body.operation_id||receipt.instance_id!==body.instance_id||receipt.op!=='advance_day'||receipt.outcome!=='APPLIED'||receipt.from_sim_day!==body.from_sim_day||receipt.to_sim_day!==body.to_sim_day||receipt.sim_day!==body.to_sim_day||receipt.reason!==body.reason||receipt.label!==MEMO_LABEL||receipt.clock_source!=='SIM_LOGICAL_CLOCK'||receipt.funds_executed!==false||receipt.f04_journal_written!==false||receipt.economic_finality_claimed!==false||typeof receipt.transport_duplicate!=='boolean'||!labeled)throw Error('INVALID_RECEIPT');
}
function validateOverlayLookup(view,original){
 const op=view?.operation;
 if(original.op==='extend_maturity'){
  if(!view||view.instance_id!==state.instance_id||view.mode!=='SIMULATED_OVERLAY'||view.label!==MEMO_LABEL||
     view.f04_journal_written!==false||view.funds_executed!==false)throw Error('UNKNOWN');
  validateExtension(op,original);return;
 }
 if(['post_recovery','post_writeoff'].includes(original.op)){
  if(!view||view.mode!=='SIMULATED_OVERLAY'||view.label!==MEMO_LABEL||view.instance_id!==original.instance_id||view.clock_source!=='SIM_LOGICAL_CLOCK'||view.funds_executed!==false||view.f04_journal_written!==false)throw Error('UNKNOWN');
  validateRecoveryReceipt(op,original,false);return;
 }
 if(!view||view.mode!=='SIMULATED_OVERLAY'||view.instance_id!==original.instance_id||!op||op.operation_id!==original.operation_id||op.outcome!=='APPLIED'||op.op!=='advance_day'||op.from_sim_day!==original.from_sim_day||op.to_sim_day!==original.to_sim_day||op.reason!==original.reason)throw Error('UNKNOWN');
}
function deskAdvanceState(){
 if(!can('overlay:command'))return {enabled:false,reason:permissionReason('overlay:command')};
 const overlay=deskData?.overlay;
 if(!overlay)return {enabled:false,reason:deskData?.overlayError||'오버레이를 불러오는 중입니다.'};
 if(overlay.status!=='BOUND')return {enabled:false,reason:overlay.reason?`${overlay.status} · ${overlay.reason}`:overlay.status};
 if(overlay.workspace_status!=='ACTIVE')return {enabled:false,reason:`workspace_status=${overlay.workspace_status}`};
 const step=diagCount(overlay.capacity?.max_step_days)?` · max_step_days=${overlay.capacity.max_step_days}`:'';
 return {enabled:true,reason:`${state.auth.permissions['overlay:command'].reason}${step}`};
}
function deskKey(c){return `${state.instance_id}:${state.state_digest}:${c.advance_id}:${deskData?.cashflow?.snapshot_digest}:${sessionGeneration}`;}
function advisoryText(body){
 if(!body)return '';
 if(body.status!=='BOUND')return `심사 기록 ${body.status} · ${body.reason}`;
 return `심사 기록 proposal=${body.proposal}${body.failed_check?` failed_check=${body.failed_check}`:''} (자문 · 승인을 막지 않음)`;
}
function deskActions(c){
 const items=[];
 const adv=deskData?.overlay?.advances?.find(row=>row.advance_id===c.advance_id);
 const extra=deskExtra.key===deskKey(c)?deskExtra:{};
 const covenant=deskData?.covenants?.advances?.find(row=>row.advance_id===c.advance_id);
 const covenantNote=covenant&&covenant.status!=='CLEAR'?`코버넌트 ${covenant.status} · ${covenant.reasons.map(reason=>reason.detail).join(' · ')}`:'';
 const add=(op,blockReason,note)=>{
  const gate=can('command:'+op)?null:permissionReason('command:'+op);
  const allowedNote=state.auth.permissions['command:'+op]?.reason||'';
  const reason=gate||blockReason;
  items.push({op,label:actionNames[op],enabled:!reason,reason:[covenantNote,reason||allowedNote,note].filter(Boolean).join(' · ')});
 };
 const overlayReason=deskData?.overlay?(deskData.overlay.reason||deskData.overlay.status):(deskData?.overlayError||'오버레이를 불러오는 중입니다.');
 if(c.phase==='OFFERED'){add('approve',null,advisoryText(extra.underwrite));add('reject',null);add('cancel',null);}
 if(c.phase==='APPROVED'){
  if(!c.settlement_id)add('bind_settlement',null);
  else{
   const preview=extra.preview;
   if(!preview)add('draw',extra.previewError?'사전점검을 확인하지 못했습니다. 노출 기록을 열지 않습니다.':'사전점검을 불러오는 중입니다.');
   else if(preview.outcome==='WOULD_REJECT')add('draw',preview.reason||preview.outcome);
   else add('draw',null,`사전점검 ${preview.outcome} · ${preview.settlement_gate}`);
  }
  add('cancel',null);
 }
 if(c.phase==='DRAWN'){
  if(!adv)add('close',overlayReason);
  else if(adv.close_ready!==true)add('close',`close_ready=${adv.close_ready} · principal_outstanding_krw=${adv.principal_outstanding_krw} · interest_due_krw=${adv.interest_due_krw} · default_interest_due_krw=${adv.default_interest_due_krw}`);
  else add('close',null,'close_ready=true');
  const proposal=(deskData?.overlay?.margin?.proposals||[]).find(item=>item.advance_id===c.advance_id);
  if(!adv)add('default',overlayReason);
  else if(!proposal)add('default',`default_eligible 제안 없음 · margin.state=${adv.margin?.state} · margin.limit=${deskData.overlay.margin.limit} · default_eligible_day=${adv.margin?.default_eligible_day}`);
  else add('default',null,`default_eligible_day=${proposal.default_eligible_day}`);
 }
 const quote=deskData?.overlay?.extension_options?.find(row=>row.advance_id===c.advance_id);
 if(c.phase==='DRAWN'||quote){
  const blocked=!can('overlay:command')?permissionReason('overlay:command'):
   deskData?.overlay?.workspace_status!=='ACTIVE'?deskData?.overlay?.workspace_status||overlayReason:
   quote?.eligible===true?null:quote?.reason||overlayReason||'NOT_BOUND';
  items.push({op:'extend_maturity',label:'만기 연장',enabled:!blocked,reason:blocked||
   `기존 만기 ${quote.maturity_day}일 · 연장 가능 ${quote.min_admissible_extension_days}–${quote.max_admissible_extension_days}일 · 사람 승인 ${quote.approvals_required}명 · SIMULATED`});
 }
 return items;
}
function deskCommandsAllowed(){return can('overlay:command')||Object.entries(state?.auth?.permissions||{}).some(([name,item])=>name.startsWith('command:')&&item.allowed);}
function renderDeskActions(){
 const c=state?.cases?.find(item=>item.advance_id===selected);
 const list=$('desk-actions');
 $('desk-extension').hidden=true;
 $('desk-extension-days').value='';$('desk-extension-labels').value='';
 if(!c||!deskData?.cashflow||deskData.forbidden||!deskCommandsAllowed()){list.replaceChildren();$('desk-next-help').textContent=deskData?.snapshotError||'';return;}
 const items=deskActions(c);
 const covenant=deskData?.covenants?.advances?.find(row=>row.advance_id===c.advance_id);
 const covenantHelp=covenant&&covenant.status!=='CLEAR'?` 코버넌트 ${covenant.status} · ${covenant.reasons.map(reason=>reason.detail).join(' · ')}`:'';
 $('desk-next-help').textContent=items.length?`${c.advance_id} · ${c.phase}. 가능 여부와 사유는 서버 응답입니다.${covenantHelp}`:`${c.advance_id} · ${c.phase}. 이 단계에서 데스크가 보낼 수 있는 작업이 없습니다.${covenantHelp}`;
 list.replaceChildren(...items.map(item=>{
  const li=document.createElement('li');
  const button=textElement('button',item.label);button.type='button';button.id=`desk-act-${item.op}`;button.dataset.deskOp=item.op;
  const reason=textElement('span',item.reason,'desk-reason');reason.id=`desk-reason-${item.op}`;
  button.setAttribute('aria-describedby',reason.id);
  if(!item.enabled)button.setAttribute('aria-disabled','true');
  button.onclick=()=>deskAct(item.op);
  li.append(button,reason);return li;
 }));
 deskFence();
}
function deskAct(op){
 const c=state?.cases?.find(item=>item.advance_id===selected);
 if(!c)return;
 const item=deskActions(c).find(entry=>entry.op===op);
 if(!item)return;
 if(!item.enabled){notice(`${item.label}: ${item.reason}`,true);return;}
 if(op==='extend_maturity'){
  const quote=deskData.overlay.extension_options.find(a=>a.advance_id===selected);
  const days=$('desk-extension-days');
  days.min=quote.min_admissible_extension_days;days.max=quote.max_admissible_extension_days;
  $('desk-extension').hidden=false;days.focus();return;
 }
 command(op,c.advance_id,{});
}
async function deskExtend(event){
 event.preventDefault();
 const c=state?.cases?.find(item=>item.advance_id===selected);
 if(!c||busy||pending||writesBlocked()||!deskActions(c).find(item=>item.op==='extend_maturity')?.enabled)return;
 if(!navigator.locks){storageBlocked=true;fence();notice('안전한 탭 간 명령 잠금이 필요합니다.',true);return;}
 const days=$('desk-extension-days').value;
 const labels=[...new Set($('desk-extension-labels').value.split(',').map(value=>value.trim()))].sort();
 const quote=deskData.overlay.extension_options.find(a=>a.advance_id===selected);
 if(!DESK_DAYS.test(days)||labels.length<quote.approvals_required||labels.some(label=>!RECOVERY_LABEL.test(label))){
  notice('연장 일수와 서로 다른 사람 승인 라벨을 확인하세요.',true);return;
 }
 const body={instance_id:state.instance_id,operation_id:'desk-extend-'+crypto.randomUUID(),op:'extend_maturity',
  advance_ref:selected,at_sim_day:deskData.overlay.sim_day,extension_days:Number(days),approvals:labels.map(approver_label=>({approver_label}))};
 await writeFenced('/api/overlay/commands',()=>body,validateOverlayReceipt,
  receipt=>notice(`만기 ${receipt.maturity_day}일로 연장 · SIMULATED · 수수료 및 자금 이동 없음`));
}
function deskFence(){
 $('desk-dossier').disabled=busy||!can('projection:read')||!state?.cases?.some(item=>item.advance_id===selected);
 $('desk-diag-refresh').disabled=busy;
 if(!$('desk')||$('desk').hidden)return;
 const blocked=busy||!!pending||writesBlocked();
 $('desk-refresh').disabled=busy;$('desk-case').disabled=busy;
 $('desk-days').disabled=blocked;$('desk-advance').disabled=blocked;
 document.querySelectorAll('#desk-actions button,#desk-extension input,#desk-extension button').forEach(button=>{button.disabled=blocked;});
 paymentFence();
 const recovery=recoveryView();
 document.querySelectorAll('#desk-recovery-controls input,#desk-recovery-controls select,#desk-recovery-controls button').forEach(control=>{control.disabled=blocked||!can('overlay:command')||!recovery.enabled;});
 $('desk-recovery-post').disabled=blocked||!can('overlay:command')||!recovery.enabled||!recovery.row?.quotes.length;
 updateTraceControls();
}
async function deskAdvance(){
 const gate=deskAdvanceState();
 if(!gate.enabled){notice(`sim_day 진행: ${gate.reason}`,true);return;}
 if(busy||pending||writesBlocked()||!state)return;
 const days=$('desk-days').value;
 if(!DESK_DAYS.test(days)){notice('진행 일수는 1 이상의 정수여야 합니다.',true);return;}
 if(!navigator.locks){storageBlocked=true;fence();notice('안전한 탭 간 명령 잠금을 지원하는 브라우저가 필요합니다.',true);return;}
 await writeFenced('/api/overlay/commands',()=>{const from=deskData.overlay.sim_day;return {instance_id:state.instance_id,operation_id:'desk-'+crypto.randomUUID(),op:'advance_day',from_sim_day:from,to_sim_day:from+Number(days),reason:'operator desk advance_day'};},validateOverlayReceipt,receipt=>notice(`sim_day ${receipt.from_sim_day} → ${receipt.to_sim_day} 반영 · SIMULATED · F04 저널은 바뀌지 않았고 자금은 움직이지 않았습니다.`));
 $('desk-advance').focus();
}
const RECOVERY_LABEL=/^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$/;
const RECOVERY_MONEY=['principal_krw','interest_krw','default_interest_krw','claim_krw','outstanding_loss_krw','residual_claim_krw'];
let recoveryDraftKey=null;
function sameRecoveryValue(a,b){
 if(a===b)return true;
 if(!a||!b||typeof a!=='object'||typeof b!=='object'||Array.isArray(a)!==Array.isArray(b))return false;
 const keys=Object.keys(a).sort(),other=Object.keys(b).sort();
 return keys.length===other.length&&keys.every((key,index)=>key===other[index]&&sameRecoveryValue(a[key],b[key]));
}
function validateRecoveryReceipt(receipt,body,envelope){
 const entry=receipt?.entry,command={...body};delete command.instance_id;delete command.operation_id;
 if(!Array.isArray(command.approvals)||!command.approvals.every(a=>a&&typeof a.approver_label==='string'&&RECOVERY_LABEL.test(a.approver_label)))throw Error('INVALID_RECEIPT');
 command.approvals=[...new Set(command.approvals.map(a=>a.approver_label))].sort().map(approver_label=>({approver_label}));
 if(!receipt||receipt.operation_id!==body.operation_id||receipt.op!==body.op||receipt.outcome!=='APPLIED'||receipt.sim_day!==body.at_sim_day||receipt.recorded_posting!==true||receipt.f04_journal_written!==false||!entry||entry.entry_id!==body.operation_id||entry.advance_id!==body.advance_ref||entry.sim_day!==body.at_sim_day||entry.entry_kind!==(body.op==='post_recovery'?'RECOVERY':'WRITEOFF')||entry.label!=='SIMULATED'||!sameRecoveryValue(entry.command,command))throw Error('INVALID_RECEIPT');
 if(envelope){
  if(receipt.label!==MEMO_LABEL||receipt.instance_id!==body.instance_id||receipt.clock_source!=='SIM_LOGICAL_CLOCK'||receipt.actor!=='LOCAL_OPERATOR_SESSION_NOT_AUTHENTICATED'||receipt.role!=='organizer'||receipt.role_provenance!=='SYNTHETIC_LOCAL_ROLE'||receipt.funds_executed!==false||receipt.economic_finality_claimed!==false||typeof receipt.transport_duplicate!=='boolean')throw Error('INVALID_RECEIPT');
 }else if(receipt.label!=='SIMULATED')throw Error('INVALID_RECEIPT');
 if(body.op==='post_recovery'&&(entry.amount_krw!==body.amount_krw||entry.quote_ref!==body.quote_ref||!sameRecoveryValue(entry.source_ref,body.source_ref)))throw Error('INVALID_RECEIPT');
}
function recoveryView(){
 const c=state?.cases.find(item=>item.advance_id===selected),overlay=deskData?.recoveryOverlay,r=overlay?.recovery;
 const unavailable=reason=>({enabled:false,reason});
 if(!c||c.phase!=='DEFAULTED')return unavailable('DEFAULTED 사례를 선택하세요.');
 if(!r||overlay.clock_source!=='SIM_LOGICAL_CLOCK'||typeof overlay.overlay_state_digest!=='string'||r.label!=='SIMULATED'||r.provisional!==true||r.proposal_only!==true||r.f04_default_called!==false||r.executionAuthorized!==false||r.reserve_binding!=='NOT_BOUND'||r.reserve_step_version!=='UNBUILT_V1'||!Array.isArray(r.advances)||!Array.isArray(r.entries))return unavailable('Recovery data unavailable or incompatible · NOT_BOUND');
 if(r.status!=='BOUND'||overlay.status!=='BOUND')return unavailable('Recovery policy NOT_BOUND');
 const row=r.advances.find(item=>item?.advance_id===selected);
 const money=value=>Number.isSafeInteger(value)&&value>=0;
 const source=value=>!!value&&Object.keys(value).sort().join()===['claim_id','payee_label','source_cut'].join()&&Object.values(value).every(v=>typeof v==='string'&&RECOVERY_LABEL.test(v));
 const recorded=e=>{
  if(!e||!['RECOVERY','WRITEOFF'].includes(e.entry_kind)||e.label!=='SIMULATED'||typeof e.entry_id!=='string'||typeof e.advance_id!=='string'||!money(e.sim_day))return false;
  if(e.entry_kind==='WRITEOFF')return money(e.residual_claim_krw)&&money(e.writeoff_principal_krw)&&e.reserve_binding==='NOT_BOUND'&&e.reserve_step_version==='UNBUILT_V1'&&Array.isArray(e.waterfall_trace)&&e.waterfall_trace.every(step=>step&&typeof step.step==='string'&&typeof step.status==='string'&&money(step.absorbed_krw));
  return money(e.amount_krw)&&source(e.source_ref)&&typeof e.quote_ref==='string'&&typeof e.waterfall_step==='string'&&(e.phase==='POST_WRITEOFF'?money(e.residual_claim_krw):e.phase==='POST_DEFAULT'&&['principal_krw','interest_krw','default_interest_krw'].every(key=>money(e.allocation?.[key])));
 };
 const entries=r.entries.filter(item=>item?.advance_id===selected);
 if(!row||r.advances.filter(item=>item?.advance_id===selected).length!==1||!['KNOWN','DEFAULT_DAY_UNKNOWN'].includes(row.default_day_status)||typeof row.writeoff_eligible!=='boolean'||!Array.isArray(row.quotes)||!r.entries.every(recorded))return unavailable('Recovery data unavailable or incompatible · NOT_BOUND');
 if(row.default_day_status==='DEFAULT_DAY_UNKNOWN'){
  if(row.quotes.length!==0)return unavailable('Recovery data unavailable or incompatible · NOT_BOUND');
  return {enabled:false,row,entries,reason:'DEFAULT_DAY_UNKNOWN · 부도일 근거 없음; 기록 차단'};
 }
 if(!money(row.default_sim_day)||!money(row.writeoff_sim_day)||!RECOVERY_MONEY.every(key=>money(row[key])||(key==='residual_claim_krw'&&row[key]===null))||!row.quotes.every(q=>q&&q.label==='SIMULATED'&&q.advance_id===selected&&q.state_digest===overlay.overlay_state_digest&&source(q.source_ref)&&typeof q.quote_ref==='string'&&RECOVERY_LABEL.test(q.quote_ref)&&money(q.available_krw)&&money(q.amount_krw)&&typeof q.waterfall_step==='string'))return unavailable('Recovery data unavailable or incompatible · NOT_BOUND');
 return {enabled:overlay.workspace_status==='ACTIVE',row,entries,reason:`SIMULATED · reserve_binding=${r.reserve_binding} · reserve_step_version=${r.reserve_step_version} · writeoff_eligible는 날짜 기준이며 서버가 최종 허용 여부를 판단합니다. · workspace_status=${overlay.workspace_status}`};
}
function clearRecoveryDraft(){
 recoveryDraftKey=null;
 $('desk-recovery-source').replaceChildren();$('desk-recovery-amount').value='';$('desk-recovery-decline').value='';
 $('desk-recovery-approval-a').checked=false;$('desk-recovery-approval-b').checked=false;
}
function paintDeskRecovery(){
 const c=state.cases.find(item=>item.advance_id===selected),view=recoveryView(),row=view.row;
 $('desk-recovery').hidden=c?.phase!=='DEFAULTED';
 $('desk-recovery-status').textContent=view.reason;
 $('desk-recovery-facts').replaceChildren();$('desk-recovery-quotes').replaceChildren();
 $('desk-recovery-entries').textContent=view.entries?JSON.stringify(view.entries,null,2):'';
 $('desk-recovery-empty').textContent=row?.quotes.length?'':'서버 회수 견적 없음 · 재원을 만들거나 추정하지 않습니다.';
 $('desk-recovery-controls').hidden=!view.enabled||currentRole()!=='organizer'||!can('overlay:command');
 const key=row&&view.enabled?JSON.stringify([state.instance_id,selected,currentRole(),deskData.recoveryOverlay.overlay_state_digest,row.quotes]):null;
 if(key!==recoveryDraftKey||!key){clearRecoveryDraft();recoveryDraftKey=key;}
 if(!row){deskFence();return;}
 const fields=['default_day_status','default_sim_day','writeoff_sim_day','writeoff_eligible',...RECOVERY_MONEY];
 for(const name of fields){const value=row[name];const dd=textElement('dd',value===null||value===undefined?'— (unavailable)':String(value));dd.dataset.field=name;$('desk-recovery-facts').append(textElement('dt',name),dd);}
 $('desk-recovery-facts').append(textElement('dt','recorded WRITEOFF'),textElement('dd',String(view.entries.some(e=>e.entry_kind==='WRITEOFF'))));
 $('desk-recovery-quotes').replaceChildren(...row.quotes.map(q=>{const tr=document.createElement('tr');for(const value of [JSON.stringify(q.source_ref),q.quote_ref,q.available_krw,q.amount_krw,q.waterfall_step])tr.append(textElement('td',String(value)));return tr;}));
 if(key&&!$('desk-recovery-source').options.length){
  const placeholder=textElement('option','회수 견적을 직접 선택하세요');placeholder.value='';
  $('desk-recovery-source').replaceChildren(placeholder,...row.quotes.map(q=>{const option=textElement('option',`${q.source_ref.claim_id} · ${q.source_ref.payee_label} · ${q.waterfall_step} · ${q.quote_ref}`);option.value=q.quote_ref;return option;}));
 }
 deskFence();
}
async function deskPostRecovery(op){
 if(busy||pending||writesBlocked()||!state)return;
 if(currentRole()!=='organizer'||!can('overlay:command')){notice(permissionReason('overlay:command'),true);return;}
 const view=recoveryView();
 if(!view.enabled){notice(view.reason,true);return;}
 const draftKey=recoveryDraftKey,quote=view.row.quotes.find(q=>q.quote_ref===$('desk-recovery-source').value);
 const amount=$('desk-recovery-amount').value,reason=$('desk-recovery-decline').value;
 if(op==='post_recovery'&&(!quote||!/^[1-9]\d*$/.test(amount)||!Number.isSafeInteger(Number(amount)))){notice('서버 견적을 선택하고 양의 안전한 정수 금액을 입력하세요.',true);return;}
 if(op==='post_writeoff'&&reason&&!RECOVERY_LABEL.test(reason)){notice('상계 거절 사유 라벨 형식을 확인하세요.',true);return;}
 const approvals=['desk-recovery-approval-a','desk-recovery-approval-b'].filter(id=>$(id).checked).map(id=>({approver_label:$(id).value}));
 if(!approvals.every(a=>RECOVERY_LABEL.test(a.approver_label))){notice('합성 승인 라벨 형식을 확인하세요.',true);return;}
 if(!navigator.locks){storageBlocked=true;fence();notice('안전한 탭 간 명령 잠금을 지원하는 브라우저가 필요합니다.',true);return;}
 await writeFenced('/api/overlay/commands',()=>{
  if(draftKey!==recoveryDraftKey||!recoveryView().enabled)throw Error('RECOVERY_DRAFT_CHANGED');
  const body={instance_id:state.instance_id,operation_id:'desk-'+crypto.randomUUID(),op,advance_ref:selected,at_sim_day:deskData.recoveryOverlay.sim_day,approvals};
  if(op==='post_recovery')Object.assign(body,{amount_krw:Number(amount),source_ref:{...quote.source_ref},quote_ref:quote.quote_ref});
  else if(reason)body.setoff_declined_reason=reason;
  return body;
 },validateOverlayReceipt,()=>notice(`${op} · SIMULATED 기록 반영 · 실제 추심·자금 이동 없음`));
}
$('desk-recovery-post').onclick=()=>{void deskPostRecovery('post_recovery');};
$('desk-recovery-writeoff').onclick=()=>{void deskPostRecovery('post_writeoff');};
$('desk-recovery-source').onchange=()=>{$('desk-recovery-amount').value='';$('desk-recovery-decline').value='';$('desk-recovery-approval-a').checked=false;$('desk-recovery-approval-b').checked=false;};
function paintDeskTiles(risk){
 const wrap=$('desk-tiles'),label=$('desk-risk-label');
 if(!risk?.risk){wrap.replaceChildren();label.textContent=risk?.error||'위험 요약을 표시하지 않습니다.';return;}
 const body=risk.risk;
 label.textContent=body.reason?`${body.label} · ${body.status} · ${body.reason}`:`${body.label} · ${body.status} · sim_day ${body.sim_day} · ${body.accounting_policy}`;
 if(body.status==='NOT_BOUND'){wrap.replaceChildren();return;}
 const last=body.stress.rows[body.stress.rows.length-1];
 const krw=value=>value===null||value===undefined?'—':number(value);
 const tiles=[['outstanding','미상환 (KRW)',krw(body.totals.outstanding_krw),'SIMULATED'],['open','열린 노출 · 기록된 노출',`${body.totals.advances_open}/${body.totals.advances_drawn}`,''],['reserve','준비금 요구액 (KRW)',krw(body.reserve.requirement_krw),'기장 안 함'],['hhi','집중도 HHI',`${body.concentration.hhi_permille===null?'—':body.concentration.hhi_permille}‰`,''],['shortfall','스트레스 부족액 (KRW)',last?krw(last.shortfall_krw):'—',last?`충격 ${last.shock_bps} bps`:''],['sim_day','sim_day',String(body.sim_day),body.terms_version]];
 wrap.replaceChildren(...tiles.map(([key,title,value,note])=>{const tile=document.createElement('div');tile.className='tile';tile.dataset.tile=key;tile.append(textElement('span',title),textElement('strong',value),textElement('small',note));return tile;}));
}
function paintDeskOverlay(){
 const overlay=deskData.overlay;
 if(!overlay){$('desk-clock').textContent=deskData.overlayError||'';$('desk-overlay-rows').replaceChildren();return;}
 $('desk-clock').textContent=`sim_day ${overlay.sim_day} · ${overlay.status}${overlay.reason?` · ${overlay.reason}`:''} · clock_source=${overlay.clock_source} · ${overlay.label}`;
 $('desk-overlay-rows').replaceChildren(...overlay.advances.map(row=>{
  const tr=document.createElement('tr');
  for(const value of [row.advance_id,row.phase,number(row.principal_outstanding_krw),number(row.interest_due_krw),number(row.default_interest_due_krw),String(row.accrued_through_sim_day),String(row.close_ready),row.margin?row.margin.state:'—'])tr.append(textElement('td',value));
  return tr;
 }));
}
function timelineRows(manifest,c,cases){
 const rows=[];
 manifest.sections.journal.body.entries.forEach((entry,index)=>{
  if(!c||entry.advance_id!==c.advance_id)return;
  const reason=manifest.sections.receipts?.body.receipts[entry.idempotency_key]?.receipt?.operator_reason;
  rows.push({key:[index,1,index],cells:[`#${index}`,'F04 저널','—',entry.op,entry.idempotency_key,typeof reason==='string'?reason:'—'],journalIndex:index,operationId:entry.idempotency_key});
 });
 const overlay=manifest.sections.overlay?manifest.sections.overlay.body.journal:[];
 overlay.forEach((entry,n)=>{
  const payload=entry.payload||{};
  const reason=typeof payload.operator_reason==='string'?payload.operator_reason:null;
  const advance=Object.hasOwn(payload,'advance_id')?payload.advance_id:payload.advance_ref;
  const claimContext=advance===undefined&&reason!==null&&typeof payload.claim_id==='string';
  const matchesClaim=item=>payload.claim_id===item.claim_id||payload.claim_id===item.settlement_id;
  const own=c&&(advance===c.advance_id||(claimContext&&matchesClaim(c)));
  const global=entry.kind==='clock'||entry.kind==='terms_binding'||(claimContext&&!cases.some(matchesClaim));
  if(!own&&!global)return;
  const detail=`operation_id=${entry.overlay_id} · `+Object.entries(payload).filter(([key,value])=>key!=='advance_id'&&key!=='advance_ref'&&key!=='operator_reason'&&['string','number','boolean'].includes(typeof value)).map(([key,value])=>`${key}=${value}`).join(' · ')+(payload.allocation?` · recorded allocation=${JSON.stringify(payload.allocation)}`:'');
  rows.push({key:[entry.after_journal_index,0,n],cells:[`@${entry.after_journal_index}`,own?'오버레이':'오버레이 · 전역',String(entry.sim_day),entry.kind,detail,reason??'—'],overlayIndex:n,overlayId:entry.overlay_id});
 });
 rows.sort((a,b)=>a.key[0]-b.key[0]||a.key[1]-b.key[1]||a.key[2]-b.key[2]);
 return rows;
}
function timelineRowElement(row){
 const tr=document.createElement('tr');
 tr.tabIndex=-1;
 tr.dataset.source=row.cells[1];
 if(row.overlayId!==undefined){tr.dataset.overlayId=String(row.overlayId);tr.dataset.overlayIndex=String(row.overlayIndex);}
 if(row.operationId!==undefined){tr.dataset.operationId=String(row.operationId);tr.dataset.journalIndex=String(row.journalIndex);}
 for(const value of row.cells)tr.append(textElement('td',value));
 return tr;
}
function receiptsWithoutJournalRows(manifest){
 const keys=new Set(manifest.sections.journal.body.entries.map(entry=>entry.idempotency_key));
 return Object.entries(manifest.sections.receipts.body.receipts).filter(([key])=>!keys.has(key));
}
function paintDeskTimeline(c){
 const body=$('desk-timeline-rows'),note=$('desk-timeline-note');
 const reasons=deskData.manifest?receiptsWithoutJournalRows(deskData.manifest)
  .filter(([,value])=>typeof value?.receipt?.operator_reason==='string'):[];
 $('desk-workspace-reasons').hidden=!reasons.length;
 $('desk-workspace-receipts').replaceChildren(...reasons.map(([key,{receipt}])=>{
  const item=textElement('li',`${key} · ${receipt.outcome} · `);
  item.append(textElement('span',receipt.operator_reason));
  return item;
 }));
 if(!deskData.manifest){body.replaceChildren();note.textContent=deskData.timelineError||'';return;}
 const rows=timelineRows(deskData.manifest,c,state.cases);
 note.textContent=`${c?c.advance_id+' 및 ':''}작업공간 이벤트 · 행 ${rows.length}건 · F04 저널과 오버레이를 같은 순서 기준(after_journal_index)으로 합쳤습니다. 오버레이 이벤트는 같은 위치의 F04 행 앞에 옵니다.`;
 body.replaceChildren(...rows.map(timelineRowElement));
}

// Repayment desk: server values only. No quote is treated as a posting promise.
let paymentPreview=null,paymentEpoch=0,paymentLoading=false,paymentNeedsRefresh=true,paymentDraftCase=null;
const paymentDrafts=new Map(),paymentReceipts=new Map();
const paymentInteger=value=>Number.isSafeInteger(value)&&value>=0;
const paymentRef=/^[A-Za-z0-9._:-]{1,64}$/;
function paymentCaseKey(){return JSON.stringify([state?.instance_id,selected]);}
function paymentRow(){return deskData?.overlay?.advances?.find(row=>row.advance_id===selected);}
function paymentIdentity(){
 const overlay=deskData?.overlay,row=paymentRow();
 return JSON.stringify([state?.instance_id,selected,$('desk-payment-amount').value,$('desk-payment-evidence').value,state?.state_digest,overlay?.overlay_state_digest,overlay?.sim_day,row?.draw_day]);
}
function invalidatePaymentPreview(){
 paymentEpoch++;paymentPreview=null;paymentLoading=false;
 $('desk-payment-quote').hidden=true;
 $('desk-payment-status').textContent='새로고침·입력·사례 변경 후 서버 미리보기가 필요합니다.';
}
function paymentGate(){
 const overlay=deskData?.overlay,row=paymentRow();
 if(!can('overlay:command'))return permissionReason('overlay:command');
 if(paymentNeedsRefresh)return '현재 상태 새로고침이 필요합니다.';
 if(!overlay||overlay.status!=='BOUND'||overlay.workspace_status!=='ACTIVE')return 'BOUND 조건과 ACTIVE 작업공간이 필요합니다.';
 if(!overlay.terms_binding||overlay.terms_binding.status!=='BOUND'||overlay.terms_binding_matches!==true||overlay.terms_binding.terms_version!==overlay.terms_version)return 'REPAYMENT_TERMS_NOT_BOUND · 먼저 명시적으로 sim_day를 진행해 조건을 연결하세요. 자동 진행하지 않습니다.';
 if(!row||!paymentInteger(row.draw_day))return '선택 사례의 기록된 인출일이 없습니다.';
 if(!/^[1-9]\d*$/.test($('desk-payment-amount').value)||!Number.isSafeInteger(Number($('desk-payment-amount').value)))return '양의 정수 모의 금액을 입력하세요.';
 const evidence=$('desk-payment-evidence').value;
 if(evidence&&!paymentRef.test(evidence))return '합성 evidence_ref 형식을 확인하세요.';
 return '';
}
function paymentFence(){
 const blocked=busy||!!pending||writesBlocked()||!can('overlay:command');
 for(const id of ['desk-payment-amount','desk-payment-evidence'])$(id).disabled=blocked;
 $('desk-payment-preview').disabled=blocked||paymentLoading||!!paymentGate();
 $('desk-payment-post').disabled=blocked||!!paymentGate()||!paymentPreview||paymentPreview.identity!==paymentIdentity();
}
function paymentQuoteValid(body,context){
 const split=body?.allocation;
 return body?.instance_id===context.instance&&body.advance_id===context.advance&&body.observed_state_digest===context.digest
  &&body.mode==='SIMULATED_OVERLAY'&&body.label===OVERLAY_LABEL&&body.provisional===true&&body.status==='BOUND'
  &&body.terms_version===context.terms&&body.funds_executed===false&&body.workspace_mutated===false&&body.write_authorized===false
  &&body.interest?.status==='BOUND'&&split?.status==='BOUND'&&paymentInteger(body.principal)
  &&['interest_due_krw','default_interest_due_krw'].every(key=>paymentInteger(body.interest[key]))
  &&['to_default_interest','to_interest','to_principal','unapplied_cash'].every(key=>paymentInteger(split[key]))
  &&['default_interest_due','interest_due','principal_outstanding'].every(key=>paymentInteger(split.remaining?.[key]))
  &&typeof body.close_ready==='boolean'&&(body.fsm_repay===null||paymentInteger(body.fsm_repay?.amount)&&paymentInteger(body.fsm_repay?.sequence));
}
function paymentCoreValid(receipt,body){
 return receipt?.operation_id===body.operation_id&&receipt.op==='post_repayment'&&receipt.outcome==='APPLIED'
  &&receipt.advance_ref===body.advance_ref&&receipt.at_sim_day===body.at_sim_day&&receipt.sim_day===body.at_sim_day&&receipt.amount_krw===body.amount_krw
  &&['evidence_ref','proposal_id'].every(key=>receipt[key]===body[key])
  &&paymentInteger(receipt.entry_no)&&receipt.entry_no>0&&paymentInteger(receipt.unapplied_before_krw)&&paymentInteger(receipt.unapplied_after_krw)
  &&['default_interest_krw','interest_krw','principal_krw','unapplied_after_krw'].every(key=>paymentInteger(receipt.allocation?.[key]))
  &&receipt.allocation.unapplied_after_krw===receipt.unapplied_after_krw
  &&['CLEAR','INTEREST_DUE','UNAPPLIED_HELD'].includes(receipt.close_gate?.status)
  &&['default_interest_due_krw','interest_due_krw','unapplied_cash_krw'].every(key=>paymentInteger(receipt.close_gate[key]))
  &&receipt.payment_basis==='UNVERIFIED_ASSERTED'&&receipt.basis==='SIM_REPAY_MEMO'
  &&(receipt.f04===null||typeof receipt.f04?.operation_id==='string'&&receipt.f04.operation_id.length>0&&typeof receipt.f04?.receipt_ref==='string'&&receipt.f04.receipt_ref.length>0)
  &&(receipt.allocation.principal_krw>0)===(receipt.f04!==null);
}
function validatePaymentReceipt(receipt,body){
 if(!paymentCoreValid(receipt,body)||receipt.instance_id!==body.instance_id||receipt.label!==MEMO_LABEL
  ||receipt.role!=='organizer'||receipt.role_provenance!=='SYNTHETIC_LOCAL_ROLE'||receipt.clock_source!=='SIM_LOGICAL_CLOCK'
  ||receipt.funds_executed!==false||receipt.economic_finality_claimed!==false||typeof receipt.transport_duplicate!=='boolean'
  ||receipt.f04_journal_written!==(receipt.f04!==null))throw Error('INVALID_REPAYMENT_RECEIPT');
}
function validatePaymentLookup(view,body,current){
 // The lookup envelope identifies this process. The immutable receipt identifies the original command.
 if(!current||current.workspace.status!=='ACTIVE'||view?.instance_id!==current.instance_id||view.workspace_status!=='ACTIVE'
  ||(current.instance_id!==body.instance_id&&current.workspace.kind!=='LOCAL_FILE_WORKSPACE')
  ||view.mode!=='SIMULATED_OVERLAY'||view.label!==MEMO_LABEL
  ||view.funds_executed!==false||view.workspace_mutated!==false||view.write_authorized!==false||view.f04_journal_written!==false
  ||!paymentCoreValid(view.operation,body))throw Error('UNKNOWN');
}
function rememberPaymentReceipt(receipt,instance){
 paymentReceipts.set(JSON.stringify([instance,receipt.advance_ref]),receipt);
 invalidatePaymentPreview();renderPaymentReceipt();
}
function renderPaymentReceipt(){
 const receipt=paymentReceipts.get(paymentCaseKey());
 $('desk-payment-receipt').hidden=!receipt;
 $('desk-payment-receipt').textContent=receipt?JSON.stringify(receipt,null,2):'';
 $('desk-payment-receipt-note').textContent=receipt?`기록된 receipt · entry_no=${receipt.entry_no} · advisory close_gate=${receipt.close_gate.status} · UNVERIFIED_ASSERTED`:deskData?.manifest?.sections.overlay?.body.journal?'서버 기록 내역입니다. 마지막 응답 receipt는 명시적 기록 또는 결과 조회 후 표시합니다.':'기록 내역 조회 불가 · 새로고침하세요.';
}
function renderPayment(){
 const key=paymentCaseKey();
 if(paymentDraftCase!==key){
  paymentDraftCase=key;const draft=paymentDrafts.get(key)||{amount:'',evidence:''};
  $('desk-payment-amount').value=draft.amount;$('desk-payment-evidence').value=draft.evidence;invalidatePaymentPreview();
 }
 if(paymentPreview&&paymentPreview.identity!==paymentIdentity())invalidatePaymentPreview();
 $('desk-payment-controls').hidden=!can('overlay:command');
 const row=paymentRow();
 $('desk-payment-dues').textContent=row?`기록된 dues · default_interest=${row.default_interest_due_krw} · interest=${row.interest_due_krw} · principal=${row.principal_outstanding_krw} · held=${row.unapplied_cash_krw} · draw_day=${row.draw_day} · sim_day=${deskData.overlay.sim_day}`:'기록된 상환 대상 없음';
 $('desk-payment-gate').textContent=`현재 advisory close_gate=${JSON.stringify(row?.close_gate??'NOT_BOUND')} · close_ready=${row?.close_ready??'NOT_BOUND'} · 자동 종결 없음`;
 const entries=deskData?.manifest?.sections.overlay?.body.journal;
 $('desk-payment-records').replaceChildren(...(entries||[]).filter(entry=>entry.kind==='repayment'&&entry.payload.advance_ref===selected).map(entry=>{
  const p=entry.payload,a=p.allocation,tr=document.createElement('tr');
  for(const value of [`${entry.overlay_id} · ${entry.sim_day}`,p.amount_krw,a.default_interest_krw,a.interest_krw,a.principal_krw,`${p.unapplied_before_krw} → ${a.unapplied_after_krw} · SIM_UNAPPLIED_MEMO`,`${p.evidence_ref??'—'} · ${p.f04_operation_id??'F04 없음'} · ${p.f04_receipt_ref??'—'}`])tr.append(textElement('td',String(value)));
  return tr;
 }));
 renderPaymentReceipt();
 if(!paymentPreview&&!paymentLoading)$('desk-payment-status').textContent=paymentGate()||'입력을 확인하고 서버 미리보기 후 명시적으로 기록하세요.';
 paymentFence();
}
for(const id of ['desk-payment-amount','desk-payment-evidence'])$(id).addEventListener('input',()=>{
 paymentDrafts.set(paymentCaseKey(),{amount:$('desk-payment-amount').value,evidence:$('desk-payment-evidence').value});
 invalidatePaymentPreview();renderPayment();
});
$('desk-payment-preview').onclick=async()=>{
 if(busy||pending||writesBlocked()||paymentLoading||paymentGate())return;
 invalidatePaymentPreview();const epoch=paymentEpoch,identity=paymentIdentity(),overlay=deskData.overlay,row=paymentRow();
 const context={instance:state.instance_id,advance:selected,digest:state.state_digest,terms:overlay.terms_version};
 paymentLoading=true;paymentFence();$('desk-payment-status').textContent='가정 배정 조회 중 · SIMULATED';
 try{
  const query=new URLSearchParams({instance_id:context.instance,draw_day:String(row.draw_day),as_of_day:String(overlay.sim_day),cash:$('desk-payment-amount').value});
  const body=await request(`/api/terms/${encodeURIComponent(selected)}/allocation?${query}`,{current:()=>epoch===paymentEpoch&&identity===paymentIdentity()});
  if(epoch!==paymentEpoch||identity!==paymentIdentity())return;
  if(!paymentQuoteValid(body,context))throw Error('INVALID_ALLOCATION');
  paymentPreview={identity,body};
  const tr=document.createElement('tr');for(const key of ['to_default_interest','to_interest','to_principal','unapplied_cash'])tr.append(textElement('td',number(body.allocation[key])));
  $('desk-payment-quote-rows').replaceChildren(tr);$('desk-payment-quote').hidden=false;
  $('desk-payment-remaining').textContent=JSON.stringify(body.allocation.remaining,null,2);
  $('desk-payment-proposals').textContent=`가정 proposal only · fsm_repay=${JSON.stringify(body.fsm_repay)} · close_ready=${body.close_ready}`;
  $('desk-payment-status').textContent='가정 미리보기 확인 · 실제 기록 배정 보장 아님 · 명시적 기록 버튼으로 한 번 제출';
 }catch{if(epoch===paymentEpoch)$('desk-payment-status').textContent='미리보기 응답을 확인하지 못했습니다. 기록을 허용하지 않습니다. 새로고침 후 다시 확인하세요.';}
 finally{if(epoch===paymentEpoch){paymentLoading=false;paymentFence();}}
};
$('desk-payment-post').onclick=async()=>{
 if(busy||pending||writesBlocked()||paymentGate()||!paymentPreview||paymentPreview.identity!==paymentIdentity())return;
 if(!navigator.locks){storageBlocked=true;fence();notice('안전한 탭 간 명령 잠금이 필요합니다.',true);return;}
 const preview=paymentPreview;
 await writeFenced('/api/overlay/commands',()=>{
  if(paymentGate()||paymentPreview!==preview||preview.identity!==paymentIdentity())throw Error('PREVIEW_CHANGED');
  const body={instance_id:state.instance_id,operation_id:'desk-repay-'+crypto.randomUUID(),op:'post_repayment',advance_ref:selected,at_sim_day:deskData.overlay.sim_day,amount_krw:Number($('desk-payment-amount').value)};
  if($('desk-payment-evidence').value)body.evidence_ref=$('desk-payment-evidence').value;
  invalidatePaymentPreview();return body;
 },validatePaymentReceipt,(receipt,body)=>{rememberPaymentReceipt(receipt,body.instance_id);notice('모의 상환 기록 · SIMULATED · UNVERIFIED_ASSERTED · close_gate는 자문이며 자동 종결하지 않습니다.');});
};

function paintDeskAudit(c){
 const panel=$('desk-audit');
 panel.hidden=currentRole()!=='auditor'||state?.auth.role!=='auditor'||!!deskData?.forbidden;
 for(const id of ['desk-audit-chain','desk-audit-receipts','desk-audit-checks','desk-audit-gaps'])$(id).replaceChildren();
 $('desk-audit-fixture').textContent='';$('desk-audit-unknown').textContent='';
 if(panel.hidden)return;
 const manifest=deskData?.manifest,audit=deskData?.audit,report=audit?.reconciliation?.report;
 const sections=manifest?.sections,overlay=sections?.overlay?.body;
 const entries=sections?.journal.body.entries,receipts=sections?.receipts.body.receipts;
 const sourcesValid=Array.isArray(entries)&&entries.every(row=>row&&typeof row.idempotency_key==='string')&&receipts&&typeof receipts==='object'&&!Array.isArray(receipts)&&Object.values(receipts).every(row=>row&&row.receipt&&typeof row.receipt==='object')&&Array.isArray(audit?.evidence?.rows)&&audit.evidence.rows.every(row=>row&&typeof row.claim_id==='string')&&(!overlay||Array.isArray(overlay.journal)&&overlay.journal.every(row=>row&&Number.isSafeInteger(row.after_journal_index)));
 const compatible=sourcesValid&&report&&report.cut===state.state_digest&&sections.reconciliation.body.cut===state.state_digest&&sections.projection.body.cut===state.state_digest&&audit.evidence.instance_id===state.instance_id&&report.fixtures_digest===sections.fixtures.body.fixtures_digest&&report.scope.overlay_state_digest===overlay?.overlay_state_digest&&(!overlay||overlay.overlay_state_digest===deskData.overlay?.overlay_state_digest);
 $('desk-audit-error').textContent=compatible?'':(audit?.reconciliation?.error||deskData?.timelineError||'Evidence snapshot unavailable or incompatible · 조회 결과를 결합하지 않습니다.');
 $('desk-audit-content').hidden=!compatible;
 if(!compatible)return;
 $('desk-audit-scope').textContent=`${manifest.label} · ${manifest.status} · cut=${report.cut} · overlay_state_digest=${overlay?.overlay_state_digest??'—'} · bank_reconciliation=${report.bank_reconciliation}`;
 $('desk-audit-chain').replaceChildren(...timelineRows(manifest,c,state.cases).map(row=>{
  const tr=timelineRowElement(row);
  const entry=row.cells[1]==='F04 저널'?entries[row.key[0]]:null;
  const receipt=entry?receipts[entry.idempotency_key]?.receipt:null;
  tr.append(textElement('td',receipt?JSON.stringify(receipt):'—'));
  return tr;
 }));
 if(c){
  const fixture=audit.evidence.rows.filter(row=>typeof c.claim_id==='string'&&row.claim_id===c.claim_id||typeof c.settlement_id==='string'&&row.claim_id===c.settlement_id);
  $('desk-audit-fixture').textContent=fixture.length?JSON.stringify(fixture,null,2):'READ_ONLY_FIXTURE · 선택 사례의 서버 식별자와 연결된 근거 없음';
 }
 $('desk-audit-receipts').replaceChildren(...receiptsWithoutJournalRows(manifest).map(([key,value])=>textElement('li',`${key} · no F04 journal row · ${JSON.stringify(value.receipt)}`)));
 $('desk-audit-checks').replaceChildren(...report.checks.map(check=>{const tr=document.createElement('tr');for(const value of [check.id,check.status,check.detail??'—'])tr.append(textElement('td',value));return tr;}));
 $('desk-audit-gaps').replaceChildren(...report.not_bound.map(row=>textElement('li',`${row.id} · ${row.status} · ${row.meaning??'—'}`)));
 $('desk-audit-unknown').textContent=JSON.stringify({unknown_policy:report.unknown_policy,unknown_unresolved:report.unknown_unresolved},null,2);
}
function invalidateDeskDiag(reason){
 // Keep the first reason until a successful refresh commits new values.
 if(!diagUnavailable)diagUnavailable=reason;
 paintDeskDiag();
}
function paintDeskDiag(){
 const label=$('desk-diag-label'),health=$('desk-diag-health'),capacity=$('desk-diag-capacity-rows'),commands=$('desk-diag-command-rows'),eventlog=$('desk-diag-eventlog'),gaps=$('desk-diag-gaps');
 health.replaceChildren();capacity.replaceChildren();commands.replaceChildren();eventlog.replaceChildren();gaps.replaceChildren();
 $('desk-diag-note').textContent='프로세스 로컬 카운터입니다. 서버 재시작 시 0부터 다시 셉니다. ACCEPTED와 REJECTED는 반환된 receipt의 결과에 따라 셉니다. 수락된 요청의 transport duplicate도 반환할 때마다 ACCEPTED에 더합니다. other.REJECTED에는 receipt 없이 HTTP 400으로 거절된 미지원 명령(UNSUPPORTED_OPERATION)도 포함됩니다. metrics 응답은 그 조회 요청 자신을 세지 않습니다. health ok는 대사 일치·내구성·출시 준비를 뜻하지 않습니다. 데스크를 열거나 역할을 바꾸거나 데스크를 새로고침하면 진단 값도 갱신됩니다. 자동 폴링·재시도·복구 조작은 없습니다. 조회 실패나 세션 변경 시 이전 값을 지우고 unavailable로 표시합니다.';
 const deniedRow=(name,text)=>{const tr=document.createElement('tr');tr.append(textElement('td',name));const cell=textElement('td',text,'unavailable');cell.colSpan=2;tr.append(cell);return tr;};
 const diagRow=(name,value,tag)=>{const tr=document.createElement('tr');for(const item of [name,value,tag])tr.append(textElement('td',item));return tr;};
 if(diagUnavailable){
  label.textContent=`진단 값을 사용할 수 없습니다. ${diagUnavailable}`;
  health.append(textElement('dt','health'),textElement('dd','unavailable','unavailable'));
  capacity.append(deniedRow('capacity','unavailable'));
  commands.append(deniedRow('metrics','unavailable'));
  eventlog.append(textElement('dt','event_log'),textElement('dd','unavailable','unavailable'));
  gaps.append(textElement('li','unavailable · 이전 값을 표시하지 않습니다'));
  return;
 }
 const diag=deskData?.diag;
 if(!diag){label.textContent='진단을 불러오는 중입니다.';return;}
 if(diag.instance_id!==state?.instance_id){label.textContent='세션이 바뀌어 이전 진단 값을 지웠습니다. 진단 새로고침으로 다시 조회하세요.';return;}
 label.textContent='마지막 조회 시점의 프로세스 진단입니다. LOCAL_OBSERVABILITY · SIMULATED.';
 const h=diag.health;
 if(h)for(const [name,value] of [['health_status',h.status],['workspace_status',h.workspace_status],['uptime_seconds',h.uptime_seconds],['mode',h.mode]])health.append(textElement('dt',name),textElement('dd',String(value)));
 else health.append(textElement('dt','health'),textElement('dd',diag.healthError||'unavailable','unavailable'));
 if(!can('metrics:read')){
  const reason=diag.metricsError||permissionReason('metrics:read');
  capacity.append(deniedRow('capacity',reason));
  commands.append(deniedRow('metrics',reason));
  return;
 }
 if(diagCounts(state,['operation_count','operation_capacity']))capacity.append(diagRow('commands.receipts',`${number(state.operation_count)}/${number(state.operation_capacity)}`,capacityLabel));
 else capacity.append(deniedRow('commands.receipts','unavailable'));
 const cap=diag.overlayCapacity;
 if(overlayCapacityOk(cap)){
  for(const name of capacityGroups)capacity.append(diagRow(`overlay.${name}`,`${number(cap[name].current)}/${number(cap[name].max)}`,cap.label));
  for(const name of capacityBounds)capacity.append(diagRow(`overlay.${name}`,number(cap[name]),cap.label));
 }else if(cap==='NOT_BOUND')capacity.append(diagRow('overlay.capacity','NOT_BOUND','NOT_BOUND'));
 else capacity.append(deniedRow('overlay.capacity','unavailable'));
 const m=diag.metrics;
 if(!m){
  const reason=diag.metricsError||'unavailable';
  commands.append(deniedRow('metrics',reason));
  eventlog.append(textElement('dt','event_log'),textElement('dd','unavailable','unavailable'));
  return;
 }
 for(const [op,counts] of Object.entries(m.counters.commands)){const tr=document.createElement('tr');for(const value of [op,number(counts.ACCEPTED),number(counts.REJECTED)])tr.append(textElement('td',value));commands.append(tr);}
 const el=m.counters.event_log;
 const lookups=m.counters.operation_lookups;
 const rejections=Object.entries(m.counters.rejections).map(([code,count])=>`${code} ${count}`).join(' · ')||'없음';
 for(const [name,value] of [['workspace',`${m.workspace.kind} · ${m.workspace.status}`],['event_log.enabled',el.enabled],['event_log.written',el.written],['event_log.errors',el.errors],['event_log.dropped',el.dropped],['event_log.max_bytes',el.max_bytes],['rejections',rejections],['operation_lookups',`KNOWN ${lookups.KNOWN} · UNKNOWN ${lookups.UNKNOWN}`]])eventlog.append(textElement('dt',name),textElement('dd',typeof value==='number'?number(value):String(value)));
 const http=Object.entries(m.counters.http_requests).filter(([,classes])=>classes['2xx']||classes['4xx']||classes['5xx']).map(([route,classes])=>`${route} 2xx ${classes['2xx']} · 4xx ${classes['4xx']} · 5xx ${classes['5xx']}`).join('\n');
 if(http)eventlog.append(textElement('dt','http_requests'),textElement('dd',http));
 for(const name of ['external_exporters','tracing','alerting','network_sinks'])gaps.append(textElement('li',`${name} · ${m[name]}`));
}
function renderDesk(){
 syncInterestTrace();
 if(!can('projection:read'))clearRecoveryDraft();
 if($('desk-dossier').dataset.case!==selected){$('desk-dossier').dataset.case=selected??'';$('desk-dossier-note').textContent='';$('desk-dossier-result').textContent='';$('desk-dossier-result').hidden=true;}
 $('desk-dossier').hidden=!can('projection:read');
 $('desk-dossier').disabled=busy||!can('projection:read')||!state?.cases?.some(item=>item.advance_id===selected);
 paintDeskAudit(state?.cases?.find(item=>item.advance_id===selected));
 if(!deskOpen())return;
 paintDeskDiag();
 if(!state||!deskData)return;
 const forbidden=$('desk-forbidden'),panel=$('desk-body');
 $('desk-error').hidden=true;
 if(deskData.forbidden){panel.hidden=true;forbidden.textContent=`운영 데스크를 표시하지 않습니다 · ${deskData.forbidden}`;forbidden.hidden=false;return;}
 forbidden.hidden=true;
 paintDeskTiles(deskData.risk);
 paintCashflow();
 const ids=state.cases.map(item=>item.advance_id);
 const select=$('desk-case');
 if([...select.options].map(option=>option.value).join()!==ids.join())select.replaceChildren(...ids.map(id=>{const option=textElement('option',id);option.value=id;return option;}));
 if(selected)select.value=selected;
 paintDeskOverlay();
 renderPayment();
 paintDeskRecovery();
 paintDeskTimeline(state.cases.find(item=>item.advance_id===selected));
 const commandsAllowed=deskCommandsAllowed();
 $('desk-commands').hidden=!commandsAllowed;
 $('desk-commands-note').hidden=commandsAllowed;
 $('desk-commands-note').textContent=commandsAllowed?'':`명령 조작 없음 · ${permissionReason('overlay:command')}`;
 const gate=deskAdvanceState();
 const advance=$('desk-advance');
 if(gate.enabled)advance.removeAttribute('aria-disabled');else advance.setAttribute('aria-disabled','true');
 $('desk-advance-reason').textContent=gate.reason;
 if(commandsAllowed)renderDeskActions();
 panel.hidden=false;
}
async function loadDeskCase(){
 const epoch=++deskEpoch;
 deskExtra={};
 const c=state?.cases?.find(item=>item.advance_id===selected);
 if(!deskOpen()||!c||!deskData?.cashflow||deskData.forbidden||!can('projection:read')){if(c&&deskOpen())renderDeskActions();return;}
 const instance=state.instance_id,digest=state.state_digest,id=c.advance_id;
 const key=deskKey(c);
 const session=sessionGeneration,snapshot=deskData.cashflow;
 const current=()=>deskOpen()&&epoch===deskEpoch&&session===sessionGeneration&&deskData?.cashflow===snapshot&&state.instance_id===instance&&state.state_digest===digest&&selected===id;
 deskExtra={key};
 renderDeskActions();
 if(c.phase==='APPROVED'&&c.settlement_id){
  try{
   const body=await request(`/api/preview/${encodeURIComponent(id)}?instance_id=${encodeURIComponent(instance)}`,{current});
   if(!current())return;
   if(body.instance_id!==instance||body.advance_id!==id||body.workspace_mutated!==false||body.write_authorized!==false||body.observed_state_digest!==digest)throw Error('INVALID_PREVIEW');
   deskExtra.preview=body;
  }catch{if(!current())return;deskExtra.previewError=true;}
 }
 if((c.phase==='OFFERED'||c.phase==='APPROVED')&&deskData.overlay){
  const day=deskData.overlay.sim_day;
  try{
   const body=await request(`/api/underwrite/${encodeURIComponent(id)}?${new URLSearchParams({instance_id:instance,sim_day:String(day)})}`,{current});
   if(!current())return;
   if(!underwriteOk(body,{advance_id:id,candidate:false,sim_day:day}))throw Error('INVALID_UNDERWRITE');
   deskExtra.underwrite=body;
  }catch{if(!current())return;}
 }
 if(current())renderDeskActions();
}
$('desk-extension').onsubmit=event=>{void deskExtend(event);};
$('desk-advance').onclick=()=>{void deskAdvance();};
$('desk-refresh').onclick=async()=>{if(busy)return;busy=true;fence();try{if(!await refresh())return;notice('운영 데스크를 다시 조회했습니다. 조회만으로 UNKNOWN을 해소하지 않습니다.');}catch{notice('운영 데스크 조회에 실패했습니다.',true);}finally{fence();}};
$('desk-diag-refresh').onclick=async()=>{if(busy)return;busy=true;fence();try{if(!await refresh())return;notice('진단 값을 다시 조회했습니다. 프로세스 카운터만 표시되며 UNKNOWN을 해소하지 않습니다.');}catch{notice('진단 조회에 실패했습니다.',true);}finally{fence();}};
$('desk-case').onchange=()=>{selected=$('desk-case').value;syncCaseUrl(selected);render();renderDesk();void loadDeskCase();void loadCaseTerms();void loadCaseSetoff();void loadCaseUnderwrite();};
function updateDeskRoute(){
 const wasOpen=!$('desk').hidden;
 if(wasOpen===deskOpen())return;
 const reading=refreshInFlight;
 invalidateRefresh();
 invalidateSlices('STALE_NAVIGATION · 데스크 이동; 이전 견적 없음');
 invalidateInterestTrace('nav');
 resetDeskView();
 applyDeskVisibility();
 if((state||reading)&&(!busy||reading)){busy=true;fence();refresh().catch(()=>notice('운영 데스크를 조회하지 못했습니다.',true)).finally(()=>{fence();});}
}
window.addEventListener('hashchange',updateDeskRoute);
applyDeskVisibility();
// SLICE INSPECTION BEGIN: GET-only, server amounts are literal text.
let slicesEpoch=0,slicesRows=[],slicesEvidence=[],selectedSlice=null;
const sliceAmounts=['slice_face_krw','outstanding_krw','encumbered_face_krw','served_krw','eligible_line_krw','exposure_krw','shortfall_krw','recourse_received_krw','shadow_discount','shadow_price'];
const sliceFalseFlags=['executionAuthorized','applied_to_fsm','funds_executed','policy_adopted','bank_debit_observed','right_cancelled','external_return_closed','legal_debtor_bound','admission_granted','workspace_mutated','title_transferred'];
function clearSliceQuote(message){
 ++slicesEpoch;
 $('slices-quote').hidden=true;
 for(const id of ['slices-quote-facts','slices-guard','slices-quote-source','slices-quote-assumptions'])$(id).replaceChildren();
 $('slices-quote-status').textContent=message;
}
function invalidateSlices(message){
 clearSliceQuote(message);slicesRows=[];selectedSlice=null;
 $('slices-rows').replaceChildren();$('slice-detail').hidden=true;
 for(const id of ['slice-links','slice-facts','slice-recourse','slice-source','slices-capacity','slices-freshness'])$(id).replaceChildren();
 $('slices-status').textContent=message;
 $('slices-reload-session').hidden=!message.startsWith('STALE_SESSION');
}
function slicesAllowed(){return deskOpen()&&can('projection:read')&&['organizer','auditor'].includes(currentRole())&&state?.auth.role===currentRole();}
function sliceLabelsOk(body){return body?.label==='SIMULATED'&&body.mode==='SHADOW_NOT_APPLIED'&&body.application==='SHADOW_NOT_APPLIED'&&body.offering==='SIMULATION_ONLY_NOT_OFFERED_V1'&&body.provisional===true&&sliceFalseFlags.every(key=>body[key]===false);}
function sliceAmountOk(value){return Number.isSafeInteger(value)&&value>=0;}
function sliceCapacityOk(value){return value?.scope==='claim_slice_registry'&&['entries','slices','non_terminal'].every(key=>sliceAmountOk(value[key]))&&value.bounds&&Object.keys(value.bounds).length>0&&Object.values(value.bounds).every(sliceAmountOk);}
function slicesValid(body){
 if(!sliceLabelsOk(body)||!Array.isArray(body.slices))return false;
 if(body.status==='NOT_BOUND')return body.slices.length===0;
 return body.status==='BOUND'&&body.read_only===true&&body.holder_first===true&&sliceAmountOk(body.sim_day)&&sliceAmountOk(body.after_journal_index)&&sliceCapacityOk(body.capacity)&&body.slices.every(row=>
  sliceLabelsOk(row)&&['slice_id','claim_id','payee_label','beneficiary_role','holder_role','tier'].every(key=>typeof row[key]==='string'&&row[key].length>0)&&
  ['PROPOSED','OPEN','IMPAIRED','RESOLVED','VOID'].includes(row.status)&&sliceAmounts.every(key=>sliceAmountOk(row[key]))&&row.holder_first===true&&typeof row.SLICE_IMPAIRMENT_ELIGIBLE==='boolean'&&typeof row.SLICE_RESOLVABLE==='boolean'&&Array.isArray(row.quotes)&&row.quotes.every(q=>sliceLabelsOk(q)&&typeof q.source_ref?.claim_id==='string'&&typeof q.source_ref?.payee_label==='string'&&typeof q.source_ref?.source_cut==='string'&&sliceAmountOk(q.available_krw)&&sliceAmountOk(q.amount_krw)&&typeof q.waterfall_step==='string'&&typeof q.quote_ref==='string'));
}
function sliceQuoteValid(q){
 if(!q||q.mode!=='SHADOW_NOT_APPLIED'||!sliceFalseFlags.filter(key=>!['executionAuthorized','title_transferred'].includes(key)).every(key=>q[key]===false)||!['SHADOW_COMPUTED','SHADOW_DEFERRED','SHADOW_NOT_BOUND','SHADOW_INPUT_UNKNOWN','SHADOW_INCONSISTENT'].includes(q.status)||!(q.detail===null||typeof q.detail==='string')||typeof q.result_digest!=='string')return false;
 // The genuine NOT_BOUND envelope omits input metadata; absence stays unavailable.
 const unbound=q.status==='SHADOW_NOT_BOUND';
 if(!(unbound&&q.missing_inputs===undefined)&&(!Array.isArray(q.missing_inputs)||!q.missing_inputs.every(value=>typeof value==='string')))return false;
 if(!(unbound&&q.input_source===undefined)&&typeof q.input_source!=='string')return false;
 if(!['shadow_slice_face_max','shadow_discount','shadow_price'].every(key=>q[key]===undefined||q[key]===null||sliceAmountOk(q[key])))return false;
 if(q.status!=='SHADOW_COMPUTED')return true;
 if(!['shadow_slice_face_max','shadow_discount','shadow_price'].every(key=>sliceAmountOk(q[key])))return false;
 const check=q.registry_check;
 return !!check&&typeof check.status==='string'&&Array.isArray(check.codes)&&check.codes.every(code=>typeof code==='string')&&sliceAmountOk(check.free_face_krw)&&sliceAmountOk(check.admissible_face_max_krw)&&sliceCapacityOk(check.capacity);
}
function sliceFacts(target,source,keys){
 $(target).replaceChildren(...keys.flatMap(key=>[textElement('dt',key),textElement('dd',source[key]===undefined?'—':typeof source[key]==='object'?JSON.stringify(source[key]):String(source[key]))]));
}
function slicePayees(){
 const row=slicesEvidence.find(item=>item.claim_id===$('slices-claim').value);
 const old=$('slices-payee').value;
 $('slices-payee').replaceChildren(...(row?.obligations||[]).map(item=>{const option=textElement('option',item.payee);option.value=item.payee;return option;}));
 if([...$('slices-payee').options].some(option=>option.value===old))$('slices-payee').value=old;
}
function sliceChoices(evidence){
 slicesEvidence=evidence?.rows||[];
 const old=$('slices-claim').value;
 $('slices-claim').replaceChildren(...slicesEvidence.map(row=>{const option=textElement('option',row.claim_id);option.value=row.claim_id;return option;}));
 if(slicesEvidence.some(row=>row.claim_id===old))$('slices-claim').value=old;
 slicePayees();
}
function paintSliceDetail(id,focus=false){
 const row=slicesRows.find(item=>item.slice_id===id);selectedSlice=row?.slice_id??null;
 $('slice-detail').hidden=!row;if(!row)return;
 $('slice-detail-title').textContent=`slice_id: ${row.slice_id} · ${row.status}`;
 sliceFacts('slice-facts',row,['claim_id','payee_label','status','beneficiary_role','holder_role','tier',...sliceAmounts,'holder_first','recourse','SLICE_IMPAIRMENT_ELIGIBLE','SLICE_RESOLVABLE','resolution','quote_ref']);
 $('slice-links').replaceChildren();
 const evidence=slicesEvidence.find(item=>item.claim_id===row.claim_id);
 if(evidence){
  const link=textElement('a',`청구 근거: ${row.claim_id}`);link.href='#evidence';
  link.onclick=event=>{event.preventDefault();location.hash='#evidence';updateDeskRoute();const target=$(`claim-evidence-${row.claim_id}`);target?.focus();target?.scrollIntoView();};
  $('slice-links').append(link);
 }else $('slice-links').append(textElement('span',`청구 근거 연결 없음: ${row.claim_id}`));
 const cases=state.cases.filter(item=>item.claim_id===row.claim_id||item.settlement_id===row.claim_id);
 for(const c of cases){const link=textElement('a',`advance evidence: ${c.advance_id}`);link.href=`?case=${encodeURIComponent(c.advance_id)}#desk`;$('slice-links').append(link);}
 if(!cases.length)$('slice-links').append(textElement('span','no linked advance'));
 $('slice-recourse-status').textContent=row.quotes.length?'서버 recourse quotes · 실행 아님':'서버 recourse quotes 없음';
 $('slice-recourse').textContent=JSON.stringify(row.quotes,null,2);
 $('slice-source').textContent=JSON.stringify(row,null,2);
 if(focus)$('slice-detail-title').focus();
}
function paintSlices(body){
 slicesRows=body.slices;
 $('slices-status').textContent=body.status==='NOT_BOUND'?'NOT_BOUND · 등록부 정책이 연결되지 않았습니다.':body.slices.length?'CURRENT_READ · 서버 등록부 조회 완료':'EMPTY · 등록된 슬라이스 없음';
 $('slices-capacity').textContent=body.capacity?JSON.stringify(body.capacity,null,2):'NOT_BOUND';
 $('slices-rows').replaceChildren(...body.slices.map(row=>{
  const tr=document.createElement('tr');
  for(const value of [row.slice_id,`${row.claim_id} · ${row.payee_label}`,row.status,row.outstanding_krw,row.served_krw,row.shortfall_krw])tr.append(textElement('td',String(value)));
  const cell=document.createElement('td'),button=textElement('button',`검사 ${row.slice_id}`);button.type='button';button.onclick=()=>paintSliceDetail(row.slice_id,true);cell.append(button);tr.append(cell);return tr;
 }));
 if(selectedSlice)paintSliceDetail(selectedSlice);
}
function sliceReadError(error){
 const code=error.message||'UNAVAILABLE';
 const detail=error.detail?.detail?` · ${JSON.stringify(error.detail.detail)}`:'';
 if(error.sessionError)return `STALE_SESSION · ${code} · 역할을 확인하고 페이지를 다시 열어 로컬 세션을 조회하세요.`;
 if(/CAPACITY/.test(code))return `CAPACITY · ${code}${detail} · 서버 용량 응답; 새 한도를 추정하지 않습니다.`;
 return `UNAVAILABLE · ${code} · 이전 견적은 current가 아닙니다. 새로고침 후 다시 검사하세요.`;
}
async function loadSlices(inspect=false){
 if(!slicesAllowed()){invalidateSlices(`FORBIDDEN · ${permissionReason('projection:read')}`);return;}
 clearSliceQuote('NO_CURRENT_QUOTE · 조회 중');
 const epoch=slicesEpoch,captured=state,token=sessionToken,role=currentRole();
 const current=()=>epoch===slicesEpoch&&state===captured&&sessionToken===token&&currentRole()===role&&slicesAllowed();
 let query='';
 if(inspect){
  const days=$('slices-days').value;
  if(!/^\d+$/.test(days)||!Number.isSafeInteger(Number(days))||!$('slices-claim').value||!$('slices-payee').value){$('slices-quote-status').textContent='INPUT_REQUIRED · expected_days에 0 이상의 정수 가정을 직접 입력하세요.';return;}
  query='?'+new URLSearchParams({quote_claim_id:$('slices-claim').value,quote_payee_label:$('slices-payee').value,expected_days:days});
 }
 slicesRows=[];$('slices-rows').replaceChildren();$('slice-detail').hidden=true;$('slices-capacity').textContent='';$('slices-freshness').textContent='';
 $('slices-status').textContent='READING · 등록부 조회 중';$('slices-reload-session').hidden=true;
 try{
  const before=await request('/api/overlay',{current});if(!current())return;
  if(!overlayOk(before,captured)||typeof before.overlay_state_digest!=='string')throw Error('STALE_SNAPSHOT');
  const body=await request('/api/overlay/slices'+query,{current});if(!current())return;
  const after=await request('/api/overlay',{current});if(!current())return;
  if(!overlayOk(after,captured)||before.overlay_state_digest!==after.overlay_state_digest||before.sim_day!==after.sim_day||body.status==='BOUND'&&body.sim_day!==after.sim_day)throw Error('STALE_SNAPSHOT');
  if(!slicesValid(body)||inspect&&body.status==='BOUND'&&!sliceQuoteValid(body.quote))throw Error('INVALID_SLICE_RESPONSE');
  paintSlices(body);
  $('slices-freshness').textContent=`GET bracket · instance=${captured.instance_id} · F04=${captured.state_digest} · overlay=${after.overlay_state_digest} · sim_day=${after.sim_day}. 로컬 변화 검사이며 atomic snapshot·소유권 인증 아님.`;
  if(inspect&&body.status==='BOUND'){
   const q=body.quote;
   $('slices-quote-status').textContent=`CURRENT_READ · ${q.status}${q.detail===null||q.detail===undefined?'':` · ${q.detail}`}`;
   $('slices-quote-assumptions').textContent=query;
   sliceFacts('slices-quote-facts',q,['status','detail','missing_inputs','shadow_slice_face_max','shadow_discount','shadow_price','input_source','result_digest']);
   $('slices-guard').textContent=q.registry_check?JSON.stringify(q.registry_check,null,2):'NOT_BOUND · registry_check 없음';
   $('slices-quote-source').textContent=JSON.stringify(q,null,2);$('slices-quote').hidden=false;
  }else $('slices-quote-status').textContent=body.status==='NOT_BOUND'?'NOT_BOUND · 견적을 사용할 수 없습니다.':'NO_CURRENT_QUOTE · 가정 입력 후 검사';
 }catch(error){if(current())invalidateSlices(sliceReadError(error));}
}
$('slices-reload-session').onclick=()=>location.reload();
$('slices-refresh').onclick=()=>{if(!busy)void loadSlices();};
$('slices-inspect').onclick=()=>{if(!busy)void loadSlices(true);};
for(const id of ['slices-claim','slices-payee','slices-days'])$(id).addEventListener('input',()=>{clearSliceQuote('STALE_INPUT · 입력이 바뀌었습니다. 다시 검사하세요.');if($('slices-status').textContent.startsWith('READING'))$('slices-status').textContent='STALE_INPUT · 조회가 취소되었습니다. 다시 검사하거나 새로고침하세요.';if(id==='slices-claim')slicePayees();});
// SLICE INSPECTION END
// INTEREST TRACE BEGIN
const traceState={open:false,epoch:0,caseId:null,cutKey:null,stateRef:null,deskRef:null,status:'idle',data:null};
const TRACE_EVENT_KINDS=['margin_call','margin_cure','margin_acceleration','default_eligible_proposal','default_anchor','WRITEOFF','acceleration_event'];
const TRACE_DIAG_SCOPES=['computed','segments','payments'];
const TRACE_DIAG_STATUSES=['NOT_BOUND','NOT_APPLICABLE'];
const traceObj=value=>!!value&&typeof value==='object'&&!Array.isArray(value);
const traceInt=value=>Number.isSafeInteger(value)&&value>=0;
const traceStr=value=>typeof value==='string'&&value.length>0;
const traceFrac=value=>typeof value==='string'&&/^(0|[1-9][0-9]*)\/[1-9][0-9]*$/.test(value);
const traceDigits=value=>typeof value==='string'&&/^(0|[1-9][0-9]*)$/.test(value);
const traceStatusBlock=value=>traceObj(value)&&Object.keys(value).sort().join()==='reason,status'&&['NOT_BOUND','NOT_APPLICABLE'].includes(value.status)&&traceStr(value.reason)&&(value.status!=='NOT_APPLICABLE'||value.reason==='NOT_DRAWN');
const traceComp=value=>traceObj(value)&&Object.keys(value).length===8&&traceInt(value.days)&&traceInt(value.rate_bps)&&traceInt(value.posted_krw)&&traceFrac(value.cumulative_before)&&traceFrac(value.cumulative_after)&&traceFrac(value.exact_increment)&&traceFrac(value.remainder_before)&&traceFrac(value.remainder_after);
const fmtRaw=value=>value===null||value===undefined?'—':String(value);
const fmtKrw=value=>Number.isSafeInteger(value)?number(value):'—';
function traceAllowed(){return deskOpen()&&['organizer','auditor'].includes(currentRole())&&state?.auth?.role===currentRole()&&can('projection:read');}
function traceCut(desk){
 // overlay is absent when the portfolio snapshot is INCOMPLETE (or for
 // disposable books whose cut never matches the cashflow section), so fall
 // back to the cut recovery already verified against the same overlay.
 return desk?.overlay||desk?.recoveryOverlay||desk?.snapshot?.cut||null;
}
function traceCutKey(){
 if(!state||!deskData)return null;
 const cut=traceCut(deskData);
 const ov=cut?.overlay_state_digest??'';
 const day=cut?.sim_day??'';
 const man=deskData.manifest?.content_digest??'';
 return `${state.instance_id}|${state.state_digest}|${ov}|${day}|${man}|${sessionGeneration}|${currentRole()}`;
}
function clearEvidenceHighlights(){
 for(const id of ['desk-audit-chain','desk-timeline-rows']){
  const tbody=$(id);
  if(!tbody)continue;
  for(const tr of tbody.rows)tr.removeAttribute('data-evidence-selected');
 }
}
function clearTraceContent(){
 clearEvidenceHighlights();
 for(const id of ['desk-trace-cut','desk-trace-totals','desk-trace-diagnostics','desk-trace-segments','desk-trace-payments','desk-trace-events']){
  const el=$(id);
  if(el)el.replaceChildren();
 }
 if($('desk-trace-nav-status'))$('desk-trace-nav-status').textContent='';
 if($('desk-trace-drilldown'))$('desk-trace-drilldown').hidden=true;
 if($('desk-trace-drilldown-json'))$('desk-trace-drilldown-json').textContent='';
 if($('desk-trace-raw'))$('desk-trace-raw').textContent='';
 if($('desk-trace-body'))$('desk-trace-body').hidden=true;
}
function traceSetState(nextStatus,message){
 traceState.status=nextStatus;
 const panel=$('desk-interest-trace'),body=$('desk-trace-body'),status=$('desk-trace-status');
 if(panel){panel.dataset.state=nextStatus;panel.setAttribute('aria-busy',String(nextStatus==='loading'));}
 if(body)body.setAttribute('aria-busy',String(nextStatus==='loading'));
 if(status)status.textContent=message;
}
function updateTraceControls(){
 const openBtn=$('desk-trace-open'),closeBtn=$('desk-trace-close'),body=$('desk-trace-body');
 if(!openBtn||!closeBtn)return;
 const hasCase=!!state?.cases?.some(item=>item.advance_id===selected);
 const allowed=traceAllowed();
 openBtn.disabled=busy||refreshInFlight||!allowed||!hasCase||traceState.status==='loading';
 openBtn.setAttribute('aria-expanded',String(traceState.open&&!!body&&!body.hidden));
 openBtn.textContent=traceState.open?'이자 설명 다시 조회 (GET)':'이자 설명 열기 (GET)';
 closeBtn.hidden=!traceState.open&&traceState.status!=='loading';
 closeBtn.disabled=busy||refreshInFlight;
}
function invalidateInterestTrace(reason){
 ++traceState.epoch;
 traceState.open=false;traceState.data=null;traceState.caseId=null;traceState.cutKey=null;traceState.stateRef=null;traceState.deskRef=null;
 clearTraceContent();
 if(reason==='forbidden'){
  traceSetState('forbidden',`${currentRole()} · ${permissionReason('projection:read')} · 이자 설명 요청을 보내지 않습니다.`);
 }else if(reason==='refresh'){
  traceSetState('idle','상태를 다시 조회하는 중입니다. 이전 이자 설명을 비웠습니다.');
 }else if(reason==='role'){
  traceSetState('idle','역할이 변경되어 이전 이자 설명을 비웠습니다.');
 }else if(reason==='nav'){
  traceSetState('idle','운영 데스크를 벗어나 이전 이자 설명을 비웠습니다.');
 }else{
  traceSetState('idle','사례를 선택한 뒤 이자 설명 열기(GET)를 눌러 서버 기록을 조회하세요.');
 }
 updateTraceControls();
}
function traceTermsBindingValid(binding){
 return binding===null||(traceObj(binding)&&Object.keys(binding).length===3&&traceStr(binding.terms_version)&&traceStr(binding.status)&&traceInt(binding.sim_day));
}
function traceTotalsValid(totals){
 if(traceStatusBlock(totals))return true;
 if(!traceObj(totals)||totals.status!=='COMPUTED'||totals.reconciled!==true)return false;
 if(!traceObj(totals.posted_krw)||!traceInt(totals.posted_krw.contract)||!traceInt(totals.posted_krw.default))return false;
 if(!traceObj(totals.cumulative_exact)||!traceFrac(totals.cumulative_exact.contract)||!traceFrac(totals.cumulative_exact.default))return false;
 if(!traceObj(totals.repayment)||!['paid_default_krw','paid_interest_krw','principal_krw','unapplied_cash_krw','postings'].every(key=>traceInt(totals.repayment[key])))return false;
 if(!traceObj(totals.recovery_paid)||!['paid_default_krw','paid_interest_krw','principal_recovered_krw'].every(key=>traceInt(totals.recovery_paid[key])))return false;
 if(!traceObj(totals.writeoff_adjustments)||!['writeoff_principal_krw','accrued_interest_reversed_krw','suspended_interest_released_krw'].every(key=>traceInt(totals.writeoff_adjustments[key])))return false;
 if(!traceInt(totals.residual_recovery_krw))return false;
 const rf=totals.recovery_fold;
 if(!traceObj(rf)||!['principal_recovered_krw','paid_interest_krw','paid_default_krw','written_off_krw'].every(key=>traceInt(rf[key])))return false;
 if(!(rf.residual_claim_krw===null||traceInt(rf.residual_claim_krw))||!(rf.writeoff_sim_day===null||traceInt(rf.writeoff_sim_day)))return false;
 const dr=totals.due_reader;
 if(!traceObj(dr)||!traceInt(dr.interest_due_krw)||!traceInt(dr.default_interest_due_krw))return false;
 const rp=dr.recovery_position;
 return rp===null||(traceObj(rp)&&['principal_krw','interest_krw','default_interest_krw','claim_krw'].every(key=>traceInt(rp[key])));
}
function traceSegmentValid(seg,advanceId,totalsStatus){
 if(!traceObj(seg)||!traceInt(seg.overlay_index)||!traceStr(seg.overlay_id)||!traceInt(seg.after_journal_index)||!traceInt(seg.sim_day))return false;
 const p=seg.recorded_payload;
 if(!traceObj(p)||p.advance_id!==advanceId||!traceStr(p.tier)||!traceStr(p.terms_version))return false;
 if(!['principal','draw_day','maturity_day','from_day','to_day','contractual_days','default_days','contract_bps','default_bps','posted_contract_krw','posted_default_krw'].every(key=>traceInt(p[key])))return false;
 if(!traceFrac(p.cumulative_contract_exact)||!traceFrac(p.cumulative_default_exact))return false;
 if(p.recovery_witness!==undefined){
  const rw=p.recovery_witness;
  if(!traceObj(rw)||rw.policy_version!=='DEFAULT_RECOVERY_V1'||!traceInt(rw.denominator)||!(rw.stop_day===null||traceInt(rw.stop_day)))return false;
 }
 const comp=seg.components;
 if(totalsStatus==='COMPUTED')return traceObj(comp)&&comp.status==='COMPUTED'&&traceComp(comp.contract)&&traceComp(comp.default);
 return traceStatusBlock(comp)&&comp.status===totalsStatus;
}
function tracePaymentValid(pay,advanceId){
 if(!traceObj(pay)||!traceInt(pay.overlay_index)||!traceStr(pay.overlay_id)||!traceInt(pay.after_journal_index)||!traceInt(pay.sim_day))return false;
 if(pay.payment_basis!=='UNVERIFIED_ASSERTED'||!['repayment','RECOVERY'].includes(pay.kind))return false;
 const p=pay.recorded_payload;
 if(!traceObj(p))return false;
 if(pay.kind==='repayment'){
  if(p.advance_ref!==advanceId||p.label!=='SIMULATED'||p.basis!=='SIM_REPAY_MEMO')return false;
  if(!traceInt(p.amount_krw)||!traceInt(p.unapplied_before_krw))return false;
  if(!traceObj(p.allocation)||!['default_interest_krw','interest_krw','principal_krw','unapplied_after_krw'].every(key=>traceInt(p.allocation[key])))return false;
  if(!traceObj(p.witness)||!['denominator','paid_interest_krw','paid_default_krw','principal_before_krw'].every(key=>traceInt(p.witness[key]))||!traceDigits(p.witness.accrued_interest_num)||!traceDigits(p.witness.accrued_default_num))return false;
  if(!traceObj(p.terms_binding)||!traceStr(p.terms_binding.terms_version))return false;
  if(!(p.f04_operation_id===null||traceStr(p.f04_operation_id))||!(p.f04_receipt_ref===null||traceStr(p.f04_receipt_ref)))return false;
  if(p.evidence_ref!==undefined&&typeof p.evidence_ref!=='string')return false;
  if(p.proposal_id!==undefined&&typeof p.proposal_id!=='string')return false;
 }else{
  if(p.advance_id!==advanceId||!traceInt(p.amount_krw)||!['POST_DEFAULT','POST_WRITEOFF'].includes(p.phase))return false;
  if(p.phase==='POST_DEFAULT'&&(!traceObj(p.allocation)||!['default_interest_krw','interest_krw','principal_krw'].every(key=>traceInt(p.allocation[key]))))return false;
  if(p.phase==='POST_WRITEOFF'&&p.residual_claim_krw!==undefined&&!traceInt(p.residual_claim_krw))return false;
 }
 if(pay.f04_receipt!==null&&(!traceObj(pay.f04_receipt)||!traceStr(pay.f04_receipt.operation_id)||pay.f04_receipt.outcome!=='ACCEPTED'||pay.f04_receipt.funds_executed!==false||pay.f04_receipt.economic_finality_claimed!==false))return false;
 if(pay.f04_journal_row!==null&&(!traceObj(pay.f04_journal_row)||!traceInt(pay.f04_journal_row.journal_index)||!traceObj(pay.f04_journal_row.entry)||!traceStr(pay.f04_journal_row.entry.op)||!traceStr(pay.f04_journal_row.entry.idempotency_key)||pay.f04_journal_row.entry.advance_id!==advanceId))return false;
 return true;
}
function traceEventValid(ev){
 return traceObj(ev)&&traceInt(ev.overlay_index)&&traceStr(ev.overlay_id)&&traceInt(ev.after_journal_index)&&traceInt(ev.sim_day)&&TRACE_EVENT_KINDS.includes(ev.kind)&&traceObj(ev.recorded_payload);
}
function traceDiagValid(diag){
 return traceObj(diag)&&TRACE_DIAG_SCOPES.includes(diag.scope)&&TRACE_DIAG_STATUSES.includes(diag.status)&&traceStr(diag.reason);
}
function traceValid(body,expected){
 if(!traceObj(body)||body.format!=='KIX_CAPITAL_INTEREST_TRACE_V1'||body.label!=='SIMULATED'||body.mode!=='READ_ONLY_INTEREST_TRACE'||body.clock_source!=='SIM_LOGICAL_CLOCK')return false;
 if(body.funds_executed!==false||body.workspace_mutated!==false||body.write_authorized!==false)return false;
 if(typeof body.drawn!=='boolean'||!traceInt(body.sim_day))return false;
 if(body.advance_id!==expected.advanceId||body.instance_id!==expected.instanceId)return false;
 if(!digestOk(body.trace_digest)||!digestOk(body.observed_state_digest))return false;
 const cut=body.cut;
 if(!traceObj(cut)||!digestOk(cut.state_digest)||!digestOk(cut.overlay_state_digest)||!traceInt(cut.journal_length)||!traceInt(cut.overlay_journal_length)||!traceTermsBindingValid(cut.terms_binding))return false;
 if(cut.state_digest!==body.observed_state_digest||cut.state_digest!==expected.stateDigest)return false;
 if(!traceTotalsValid(body.totals))return false;
 if(expected.overlayCut){
  if(cut.overlay_state_digest!==expected.overlayCut.overlay_state_digest||body.sim_day!==expected.overlayCut.sim_day)return false;
 }else{
  if(!expected.termsUnavailable||!traceStatusBlock(body.totals)||body.totals.status!=='NOT_BOUND')return false;
 }
 if(expected.manifest){
  const entries=expected.manifest.sections?.journal?.body?.entries;
  if(!Array.isArray(entries)||entries.length!==cut.journal_length)return false;
  if(expected.manifest.format==='KIX_CAPITAL_EXPORT_MANIFEST_V3'){
   const ov=expected.manifest.sections?.overlay?.body;
   if(!ov||ov.overlay_state_digest!==cut.overlay_state_digest||!Array.isArray(ov.journal)||ov.journal.length!==cut.overlay_journal_length)return false;
  }else if(cut.overlay_journal_length!==0)return false;
 }
 if(!Array.isArray(body.segments)||!Array.isArray(body.payments)||!Array.isArray(body.events)||!Array.isArray(body.diagnostics))return false;
 if(!body.segments.every(seg=>traceSegmentValid(seg,body.advance_id,body.totals.status)))return false;
 if(!body.payments.every(pay=>tracePaymentValid(pay,body.advance_id)))return false;
 if(!body.events.every(traceEventValid)||!body.diagnostics.every(traceDiagValid))return false;
 return true;
}
function traceManifestMatches(trace,manifest){
 if(!trace||!manifest||!manifest.sections)return false;
 const entries=manifest.sections.journal?.body?.entries;
 if(!Array.isArray(entries)||entries.length!==trace.cut.journal_length)return false;
 if(manifest.format==='KIX_CAPITAL_EXPORT_MANIFEST_V3'){
  const ov=manifest.sections.overlay?.body;
  return !!ov&&ov.overlay_state_digest===trace.cut.overlay_state_digest&&Array.isArray(ov.journal)&&ov.journal.length===trace.cut.overlay_journal_length;
 }
 return trace.cut.overlay_journal_length===0;
}
function navigateTraceEvidence(ref){
 if(!traceState.data||traceState.data.advance_id!==selected)return;
 clearEvidenceHighlights();
 const drilldown=$('desk-trace-drilldown'),title=$('desk-trace-drilldown-title'),pre=$('desk-trace-drilldown-json'),nav=$('desk-trace-nav-status');
 drilldown.hidden=false;
 title.textContent=`선택한 근거 상세 · ${ref.label}`;
 pre.textContent=JSON.stringify(ref.detail,null,2);
 if(ref.unlinkedF04){
  nav.textContent=`F04 영수증·저널 연계 없음 (${ref.label}) · 패널 상세에 오버레이 기록 원본을 표시했습니다.`;
  drilldown.focus();
  return;
 }
 if(!traceManifestMatches(traceState.data,deskData?.manifest)){
  nav.textContent=`매니페스트 근거 표를 사용할 수 없거나 절단면이 다릅니다 (${ref.label}) · 패널 상세에 원본을 표시했습니다.`;
  drilldown.focus();
  return;
 }
 const auditVisible=!$('desk-audit').hidden&&!$('desk-audit-content').hidden&&$('desk-audit-chain').rows.length>0;
 const timelineVisible=$('desk-timeline-rows').rows.length>0;
 const matchRow=tbody=>{
  const rows=[...tbody.rows];
  if(ref.matchKind==='overlay')return rows.find(tr=>tr.dataset.overlayId===String(ref.overlayId)&&tr.dataset.overlayIndex===String(ref.overlayIndex));
  if(ref.matchKind==='f04')return rows.find(tr=>tr.dataset.operationId===String(ref.operationId)&&(ref.journalIndex===null||tr.dataset.journalIndex===String(ref.journalIndex)));
  return null;
 };
 let target=null,where='';
 if(auditVisible){
  target=matchRow($('desk-audit-chain'));
  if(target)where='auditor 근거 체인(#desk-audit-chain)';
 }
 if(!target&&timelineVisible){
  target=matchRow($('desk-timeline-rows'));
  if(target)where=auditVisible?'사례 타임라인(#desk-timeline-rows · auditor 체인 대체)':(currentRole()==='auditor'?'사례 타임라인(#desk-timeline-rows · auditor 체인 비활성 대체)':'사례 타임라인(#desk-timeline-rows)');
 }
 if(target){
  target.dataset.evidenceSelected='true';
  target.scrollIntoView({block:'nearest'});
  target.focus();
  nav.textContent=`근거 이동 완료 · ${ref.label} → ${where} (패널 상세에도 원본 표시)`;
 }else{
  nav.textContent=`일치하는 근거 행을 찾지 못했습니다 (${ref.label}) · 패널 상세에 기록 원본을 표시했습니다.`;
  drilldown.focus();
 }
}
function traceFacts(targetId,rows){
 $(targetId).replaceChildren(...rows.flatMap(([field,label,value])=>{
  const dt=textElement('dt',label),dd=textElement('dd',value);
  dd.dataset.field=field;
  return [dt,dd];
 }));
}
function traceRefButton(label,ariaLabel,ref){
 const button=textElement('button',label);
 button.type='button';
 button.setAttribute('aria-label',ariaLabel);
 button.onclick=()=>navigateTraceEvidence(ref);
 return button;
}
function paintInterestTrace(body){
 traceState.data=body;
 const t=body.totals;
 const nextState=t.status==='NOT_BOUND'?'unavailable':(t.status==='NOT_APPLICABLE'||(body.segments.length===0&&body.payments.length===0&&body.events.length===0))?'empty':'ready';
 const statusMsg=nextState==='unavailable'
  ?`SIMULATED · NOT_BOUND · ${body.advance_id} · ${fmtRaw(t.reason)} · 계산된 합계·구성 수치를 표시하지 않습니다.`
  :nextState==='empty'
   ?(t.status==='NOT_APPLICABLE'
     ?`SIMULATED · EMPTY · ${body.advance_id} · NOT_APPLICABLE (${fmtRaw(t.reason)}) · 인출 전 사례라 발생 이력이 없습니다.`
     :`SIMULATED · EMPTY · ${body.advance_id} · COMPUTED · ${body.diagnostics.map(d=>d.reason).join(' · ')||'NO_POSTINGS_YET'} · 아직 게시된 이자 구간이 없습니다.`)
   :`SIMULATED · READY · ${body.advance_id} · sim_day=${fmtRaw(body.sim_day)} · 구간 ${fmtRaw(body.segments.length)}건 · 지급·회수 ${fmtRaw(body.payments.length)}건 · 이벤트 ${fmtRaw(body.events.length)}건 · 서버 기록 그대로 표시(브라우저 계산 없음)`;
 traceSetState(nextState,statusMsg);
 $('desk-trace-body').hidden=false;
 const binding=body.cut.terms_binding;
 traceFacts('desk-trace-cut',[
  ['advance_id','advance_id',fmtRaw(body.advance_id)],
  ['label_mode','label · mode',`${fmtRaw(body.label)} · ${fmtRaw(body.mode)}`],
  ['drawn_clock','drawn · sim_day · clock_source',`drawn=${fmtRaw(body.drawn)} · sim_day=${fmtRaw(body.sim_day)} · ${fmtRaw(body.clock_source)}`],
  ['trace_digest','trace_digest',fmtRaw(body.trace_digest)],
  ['state_digest','cut.state_digest',fmtRaw(body.cut.state_digest)],
  ['overlay_state_digest','cut.overlay_state_digest',fmtRaw(body.cut.overlay_state_digest)],
  ['lengths','journal_length · overlay_journal_length',`journal=${fmtRaw(body.cut.journal_length)} · overlay=${fmtRaw(body.cut.overlay_journal_length)}`],
  ['terms_binding','cut.terms_binding',binding?`${fmtRaw(binding.terms_version)} · ${fmtRaw(binding.status)} · sim_day=${fmtRaw(binding.sim_day)}`:'null'],
  ['non_execution','non-execution flags',`funds_executed=${fmtRaw(body.funds_executed)} · workspace_mutated=${fmtRaw(body.workspace_mutated)} · write_authorized=${fmtRaw(body.write_authorized)}`],
 ]);
 if(t.status!=='COMPUTED'){
  traceFacts('desk-trace-totals',[
   ['status','totals.status',fmtRaw(t.status)],
   ['reason','totals.reason',fmtRaw(t.reason)],
  ]);
 }else{
  const rp=t.due_reader.recovery_position;
  traceFacts('desk-trace-totals',[
   ['status','totals.status · reconciled',`${fmtRaw(t.status)} · reconciled=${fmtRaw(t.reconciled)}`],
   ['posted_krw','posted_krw (계약 · 연체 분리)',`contract=${fmtKrw(t.posted_krw.contract)} KRW · default=${fmtKrw(t.posted_krw.default)} KRW`],
   ['cumulative_exact','cumulative_exact (정확 분수)',`contract=${fmtRaw(t.cumulative_exact.contract)} · default=${fmtRaw(t.cumulative_exact.default)}`],
   ['due_reader','due_reader (미지급 잔액)',`interest_due_krw=${fmtKrw(t.due_reader.interest_due_krw)} KRW · default_interest_due_krw=${fmtKrw(t.due_reader.default_interest_due_krw)} KRW`],
   ['repayment','repayment (UNVERIFIED_ASSERTED)',`postings=${fmtRaw(t.repayment.postings)} · default=${fmtKrw(t.repayment.paid_default_krw)} KRW · interest=${fmtKrw(t.repayment.paid_interest_krw)} KRW · principal=${fmtKrw(t.repayment.principal_krw)} KRW · unapplied=${fmtKrw(t.repayment.unapplied_cash_krw)} KRW`],
   ['recovery_paid','recovery_paid (UNVERIFIED_ASSERTED)',`default=${fmtKrw(t.recovery_paid.paid_default_krw)} KRW · interest=${fmtKrw(t.recovery_paid.paid_interest_krw)} KRW · principal=${fmtKrw(t.recovery_paid.principal_recovered_krw)} KRW`],
   ['writeoff_adjustments','writeoff_adjustments',`principal=${fmtKrw(t.writeoff_adjustments.writeoff_principal_krw)} KRW · accrued_reversed=${fmtKrw(t.writeoff_adjustments.accrued_interest_reversed_krw)} KRW · suspended_released=${fmtKrw(t.writeoff_adjustments.suspended_interest_released_krw)} KRW`],
   ['residual_recovery_krw','residual_recovery_krw',`${fmtKrw(t.residual_recovery_krw)} KRW`],
   ['recovery_fold','recovery_fold',`written_off=${fmtKrw(t.recovery_fold.written_off_krw)} KRW · residual_claim=${t.recovery_fold.residual_claim_krw===null?'—':`${fmtKrw(t.recovery_fold.residual_claim_krw)} KRW`} · writeoff_sim_day=${fmtRaw(t.recovery_fold.writeoff_sim_day)}`],
   ['recovery_position','due_reader.recovery_position',rp?`principal=${fmtKrw(rp.principal_krw)} KRW · interest=${fmtKrw(rp.interest_krw)} KRW · default=${fmtKrw(rp.default_interest_krw)} KRW · claim=${fmtKrw(rp.claim_krw)} KRW`:'null'],
  ]);
 }
 $('desk-trace-diagnostics').replaceChildren(...(body.diagnostics.length
  ?body.diagnostics.map(d=>textElement('li',`${fmtRaw(d.scope)} · ${fmtRaw(d.status)} · ${fmtRaw(d.reason)}`))
  :[textElement('li','진단 경고 없음')]));
 const segBody=$('desk-trace-segments');
 if(!body.segments.length){
  const tr=document.createElement('tr'),td=textElement('td',`기록된 발생 구간 없음 (${body.diagnostics.map(d=>d.reason).join(' · ')||'empty'})`);
  td.colSpan=6;tr.append(td);segBody.replaceChildren(tr);
 }else{
  segBody.replaceChildren(...body.segments.map(seg=>{
   const tr=document.createElement('tr'),p=seg.recorded_payload,comp=seg.components;
   tr.dataset.overlayIndex=String(seg.overlay_index);tr.dataset.overlayId=seg.overlay_id;
   const formatBucket=bucket=>{
    if(comp.status!=='COMPUTED')return `${fmtRaw(comp.status)} · ${fmtRaw(comp.reason)}`;
    const c=comp[bucket];
    return `posted=${fmtKrw(c.posted_krw)} KRW · inc=${fmtRaw(c.exact_increment)} · cum=${fmtRaw(c.cumulative_before)}→${fmtRaw(c.cumulative_after)} · rem=${fmtRaw(c.remainder_before)}→${fmtRaw(c.remainder_after)}`;
   };
   const witness=p.recovery_witness?` · stop_day=${fmtRaw(p.recovery_witness.stop_day)}`:'';
   const cells=[
    `#${fmtRaw(seg.overlay_index)} · ${fmtRaw(seg.overlay_id)} · @${fmtRaw(seg.after_journal_index)} · sim_day=${fmtRaw(seg.sim_day)}`,
    `from=${fmtRaw(p.from_day)}→to=${fmtRaw(p.to_day)} · draw=${fmtRaw(p.draw_day)} · maturity=${fmtRaw(p.maturity_day)} · tier=${fmtRaw(p.tier)}${witness}`,
    `principal=${fmtKrw(p.principal)} KRW · contract=${fmtRaw(p.contract_bps)}bps(${fmtRaw(p.contractual_days)}d) · default=${fmtRaw(p.default_bps)}bps(${fmtRaw(p.default_days)}d)`,
    formatBucket('contract'),
    formatBucket('default'),
   ];
   for(const value of cells)tr.append(textElement('td',value));
   const refTd=document.createElement('td'),links=document.createElement('div');
   links.className='trace-links';
   links.append(traceRefButton(`오버레이 #${fmtRaw(seg.overlay_index)}`,`구간 오버레이 항목 ${seg.overlay_index} (${seg.overlay_id}) 근거 이동`,{
    matchKind:'overlay',overlayId:seg.overlay_id,overlayIndex:seg.overlay_index,
    label:`segment #${seg.overlay_index} (${seg.overlay_id})`,detail:seg,
   }));
   refTd.append(links);tr.append(refTd);
   return tr;
  }));
 }
 const payBody=$('desk-trace-payments');
 if(!body.payments.length){
  const tr=document.createElement('tr'),td=textElement('td','기록된 상환·회수 증거 없음');
  td.colSpan=5;tr.append(td);payBody.replaceChildren(tr);
 }else{
  payBody.replaceChildren(...body.payments.map(pay=>{
   const tr=document.createElement('tr'),p=pay.recorded_payload;
   tr.dataset.overlayIndex=String(pay.overlay_index);tr.dataset.overlayId=pay.overlay_id;tr.dataset.kind=pay.kind;
   const amountText=pay.kind==='repayment'
    ?`amount=${fmtKrw(p.amount_krw)} KRW · default=${fmtKrw(p.allocation.default_interest_krw)} KRW · interest=${fmtKrw(p.allocation.interest_krw)} KRW · principal=${fmtKrw(p.allocation.principal_krw)} KRW · unapplied=${fmtKrw(p.unapplied_before_krw)}→${fmtKrw(p.allocation.unapplied_after_krw)} KRW`
    :(p.phase==='POST_DEFAULT'
      ?`amount=${fmtKrw(p.amount_krw)} KRW · default=${fmtKrw(p.allocation.default_interest_krw)} KRW · interest=${fmtKrw(p.allocation.interest_krw)} KRW · principal=${fmtKrw(p.allocation.principal_krw)} KRW · ${fmtRaw(p.waterfall_step)}`
      :`amount=${fmtKrw(p.amount_krw)} KRW · POST_WRITEOFF · residual_claim=${p.residual_claim_krw===undefined?'—':`${fmtKrw(p.residual_claim_krw)} KRW`} · ${fmtRaw(p.waterfall_step)}`);
   const witnessText=pay.kind==='repayment'
    ?`f04_op=${fmtRaw(p.f04_operation_id)} · f04_rcpt=${fmtRaw(p.f04_receipt_ref)}${p.evidence_ref?` · evidence=${fmtRaw(p.evidence_ref)}`:''}${p.proposal_id?` · proposal=${fmtRaw(p.proposal_id)}`:''} · denom=${fmtRaw(p.witness.denominator)}`
    :`quote_ref=${fmtRaw(p.quote_ref)} · f04_op=null`;
   const cells=[
    `#${fmtRaw(pay.overlay_index)} · ${fmtRaw(pay.overlay_id)} · @${fmtRaw(pay.after_journal_index)} · sim_day=${fmtRaw(pay.sim_day)}`,
    `${fmtRaw(pay.kind)} · ${fmtRaw(pay.payment_basis)}${pay.kind==='RECOVERY'?` · ${fmtRaw(p.phase)}`:''}`,
    amountText,
    witnessText,
   ];
   for(const value of cells)tr.append(textElement('td',value));
   const refTd=document.createElement('td'),links=document.createElement('div');
   links.className='trace-links';
   links.append(traceRefButton(`오버레이 #${fmtRaw(pay.overlay_index)}`,`지급 오버레이 항목 ${pay.overlay_index} (${pay.overlay_id}) 근거 이동`,{
    matchKind:'overlay',overlayId:pay.overlay_id,overlayIndex:pay.overlay_index,
    label:`${pay.kind} #${pay.overlay_index} (${pay.overlay_id})`,detail:pay,
   }));
   const linkedOp=pay.f04_journal_row?.entry?.idempotency_key??(pay.kind==='repayment'?p.f04_operation_id:null);
   if(linkedOp){
    const jIdx=pay.f04_journal_row?pay.f04_journal_row.journal_index:null;
    links.append(traceRefButton(`F04 영수증 #${jIdx===null?'—':fmtRaw(jIdx)}`,`연결 F04 영수증 ${linkedOp} 근거 이동`,{
     matchKind:'f04',operationId:linkedOp,journalIndex:jIdx,
     label:`F04 receipt ${linkedOp}`,detail:{f04_receipt:pay.f04_receipt,f04_journal_row:pay.f04_journal_row,recorded_payload:pay.recorded_payload},
    }));
   }else{
    links.append(traceRefButton('F04 연계 없음 (상세)',`지급 ${pay.overlay_id} F04 연계 없음 상세 보기`,{
     unlinkedF04:true,label:`${pay.kind} #${pay.overlay_index} (${pay.overlay_id}) · f04=null`,detail:pay,
    }));
   }
   refTd.append(links);tr.append(refTd);
   return tr;
  }));
 }
 const evBody=$('desk-trace-events');
 if(!body.events.length){
  const tr=document.createElement('tr'),td=textElement('td','기록된 맥락 이벤트 없음');
  td.colSpan=5;tr.append(td);evBody.replaceChildren(tr);
 }else{
  evBody.replaceChildren(...body.events.map(ev=>{
   const tr=document.createElement('tr');
   tr.dataset.overlayIndex=String(ev.overlay_index);tr.dataset.overlayId=ev.overlay_id;tr.dataset.kind=ev.kind;
   const scalars=Object.entries(ev.recorded_payload).filter(([key,val])=>key!=='advance_id'&&['string','number','boolean'].includes(typeof val)).map(([key,val])=>`${key}=${val}`).join(' · ');
   const cells=[
    `#${fmtRaw(ev.overlay_index)} · ${fmtRaw(ev.overlay_id)} · @${fmtRaw(ev.after_journal_index)}`,
    fmtRaw(ev.sim_day),
    fmtRaw(ev.kind),
    scalars||JSON.stringify(ev.recorded_payload),
   ];
   for(const value of cells)tr.append(textElement('td',value));
   const refTd=document.createElement('td'),links=document.createElement('div');
   links.className='trace-links';
   links.append(traceRefButton(`오버레이 #${fmtRaw(ev.overlay_index)}`,`이벤트 오버레이 항목 ${ev.overlay_index} (${ev.overlay_id}) 근거 이동`,{
    matchKind:'overlay',overlayId:ev.overlay_id,overlayIndex:ev.overlay_index,
    label:`event ${ev.kind} #${ev.overlay_index} (${ev.overlay_id})`,detail:ev,
   }));
   refTd.append(links);tr.append(refTd);
   return tr;
  }));
 }
 $('desk-trace-raw').textContent=JSON.stringify(body,null,2);
 $('desk-trace-nav-status').textContent='';
 $('desk-trace-drilldown').hidden=true;
 $('desk-trace-drilldown-json').textContent='';
}
async function loadInterestTrace(){
 if(busy||refreshInFlight||!deskOpen()||!traceAllowed()||!selected||!state||!deskData||deskData.forbidden)return;
 const epoch=++traceState.epoch;
 const capturedState=state,capturedDesk=deskData,capturedToken=sessionToken;
 const capturedRole=currentRole(),capturedSession=sessionGeneration,capturedRefresh=refreshGeneration;
 const id=selected,cutKey=traceCutKey();
 const current=()=>epoch===traceState.epoch&&deskOpen()&&traceAllowed()&&!refreshInFlight&&state===capturedState&&deskData===capturedDesk&&sessionToken===capturedToken&&currentRole()===capturedRole&&sessionGeneration===capturedSession&&refreshGeneration===capturedRefresh&&selected===id;
 traceState.open=true;traceState.data=null;traceState.caseId=id;traceState.cutKey=cutKey;traceState.stateRef=capturedState;traceState.deskRef=capturedDesk;
 clearTraceContent();
 traceSetState('loading',`${id} · SIMULATED 이자 설명을 조회하는 중입니다…`);
 updateTraceControls();
 try{
  const body=await request(`/api/cases/${encodeURIComponent(id)}/interest-trace?instance_id=${encodeURIComponent(capturedState.instance_id)}`,{current});
  if(!current())return;
  const snapReasons=Array.isArray(capturedDesk.snapshot?.completeness?.reasons)?capturedDesk.snapshot.completeness.reasons:[];
  const termsUnavailable=capturedState.terms?.status==='NOT_BOUND'||capturedDesk.snapshot?.completeness?.terms==='NOT_BOUND'||snapReasons.includes('TERMS_NOT_BOUND')||snapReasons.includes('DRAW_RECEIPT_GATE_MISSING');
  const expected={
   advanceId:id,instanceId:capturedState.instance_id,stateDigest:capturedState.state_digest,
   overlayCut:traceCut(capturedDesk),manifest:capturedDesk.manifest||null,termsUnavailable,
  };
  if(!traceValid(body,expected))throw Error('INVALID_INTEREST_TRACE');
  paintInterestTrace(body);
 }catch(error){
  if(!current())return;
  clearTraceContent();
  traceState.data=null;
  const code=error?.message||'REQUEST_FAILED';
  const detail=error?.knownRejection&&error?.detail?.reason?` · ${error.detail.reason}`:'';
  traceSetState('error',`${id} · 이자 설명 조회·검증 실패 (${code}${detail}) · 부분·이전 수치를 표시하지 않습니다. 다시 시도하거나 데스크를 새로고침하세요.`);
 }finally{
  if(epoch===traceState.epoch)updateTraceControls();
 }
}
function syncInterestTrace(){
 if(!deskOpen()||!state){invalidateInterestTrace('idle');return;}
 if(!traceAllowed()){invalidateInterestTrace('forbidden');return;}
 if(!deskData||deskData.forbidden){invalidateInterestTrace(deskData?.forbidden?'forbidden':'idle');return;}
 const cutKey=traceCutKey();
 const changed=traceState.caseId!==selected||traceState.cutKey!==cutKey||traceState.stateRef!==state||traceState.deskRef!==deskData;
 if(!changed){updateTraceControls();return;}
 const wasOpen=traceState.open;
 ++traceState.epoch;
 traceState.data=null;traceState.caseId=selected??null;traceState.cutKey=cutKey;traceState.stateRef=state;traceState.deskRef=deskData;
 clearTraceContent();
 if(wasOpen&&selected&&!busy&&!refreshInFlight){
  traceState.open=true;
  void loadInterestTrace();
 }else{
  traceState.open=false;
  traceSetState('idle',selected?`${selected} · 이자 설명 열기(GET)를 눌러 서버 기록을 조회하세요.`:'사례를 선택한 뒤 이자 설명 열기(GET)를 눌러 서버 기록을 조회하세요.');
  updateTraceControls();
 }
}
function closeInterestTrace(){
 ++traceState.epoch;
 traceState.open=false;traceState.data=null;
 clearTraceContent();
 traceSetState('idle',selected?`${selected} · 이자 설명을 닫았습니다. 다시 보려면 이자 설명 열기(GET)를 누르세요.`:'이자 설명을 닫았습니다.');
 updateTraceControls();
 $('desk-trace-open')?.focus();
}
$('desk-trace-open').onclick=()=>{void loadInterestTrace();};
$('desk-trace-close').onclick=()=>{closeInterestTrace();};
// INTEREST TRACE END
// DESK END
$('offer-form').onsubmit=event=>{event.preventDefault();const amount=Number($('amount').value);if(!Number.isSafeInteger(amount)||amount<1||amount>1e12){notice('금액은 1부터 10¹² 사이의 정수여야 합니다.',true);return;}command('offer','sim-'+crypto.randomUUID().slice(0,12),{fixture_id:$('fixture').value,amount});};
$('repay').onclick=()=>{const c=state.cases.find(item=>item.advance_id===selected);const amount=Number($('repay-amount').value);if(!Number.isSafeInteger(amount)||amount<1){notice('상환 메모 금액은 양의 정수여야 합니다.',true);return;}command('repay',selected,{amount,sequence:c.next_repayment_sequence});};
$('unbound-draw').onclick=()=>{const c=state?.cases.find(item=>item.advance_id===selected);if(!c||c.phase!=='APPROVED'||c.settlement_id)return;command('draw',c.advance_id,{});};
$('refresh').onclick=async()=>{if(busy)return;busy=true;fence();try{if(!await refresh())return;notice('현재 상태를 조회했습니다. 조회만으로 UNKNOWN을 해소하지 않습니다.');}catch{notice('상태 조회에 실패했습니다.',true);}finally{fence();}};
async function pendingAction(action){
 if(busy||!navigator.locks)return;
 busy=true;fence();
 let recovered=false;
 try{
  recovered=await navigator.locks.request('kix-capital-writer',{ifAvailable:true},lock=>{
   if(!lock){notice('다른 탭의 명령 또는 결과 조회가 진행 중입니다.',true);return;}
   readPending();if(!pending||storageBlocked)return;
   return action(pending);
  });
 }finally{
  if(!recovered&&!refreshInFlight){busy=false;fence();}
 }
 // Once the receipt is verified, other tabs can write while this tab refreshes.
 if(recovered)await refreshAfterOutcome();
}
function clearMatching(original){
 readPending();
 if(storageBlocked||!pending||pending.operation_id!==original.operation_id||pending.instance_id!==original.instance_id)throw Error('PENDING_CHANGED');
 savePending(null);
}
$('recover').onclick=()=>pendingAction(async original=>{
 try{
  const {overlay,permission}=receiptLookup(original.op);
  if(!can(permission)){notice(permissionReason(permission),true);return;}
  if(overlay){
   const current=state;
   const view=await request(`/api/overlay?operation_id=${encodeURIComponent(original.operation_id)}`);
   if(original.op==='post_repayment'){
    validatePaymentLookup(view,original,current);clearMatching(original);
    rememberPaymentReceipt(view.operation,current.instance_id);
    notice('원 상환 기록을 찾았습니다. 재전송하지 않았습니다. SIMULATED · UNVERIFIED_ASSERTED');
   }else{
    validateOverlayLookup(view,original);clearMatching(original);
    notice('SIMULATED · 원 오버레이 요청이 서버에 반영되어 있습니다.');
   }
  }else{
   // Looking up a pending command from an older instance can legitimately return SESSION_CHANGED.
   const current=code=>code!=='SESSION_CHANGED'||original.instance_id===state.instance_id;
   const receipt=await request(`/api/operations/${encodeURIComponent(original.operation_id)}?instance_id=${encodeURIComponent(original.instance_id)}`,{current});
   validateReceipt(receipt,original);clearMatching(original);showReceipt(receipt);
  }
  return true;
 }
 catch(error){
  const stale=original.op==='post_repayment'&&error.message==='LOCAL_TOKEN_REQUIRED';
  notice(stale?'상환 결과는 UNKNOWN이고 쓰기는 차단됩니다. 브라우저를 새로고침한 뒤 원 요청 결과를 다시 조회하세요.':'원 요청 결과를 확정할 수 없습니다. UNKNOWN과 쓰기 차단을 유지합니다.',true);
 }
});
$('new-session').onclick=()=>pendingAction(async original=>{
 if(['post_repayment','extend_maturity'].includes(original.op))return;
 try{if(await refresh()&&original.instance_id!==state.instance_id){clearMatching(original);notice(fileWorkspaceActive()?'이전 세션 결과는 UNKNOWN입니다. 복원된 작업공간을 사용합니다. 이전 요청을 재전송하지 않았습니다.':'이전 세션 결과는 UNKNOWN입니다. 새 프로세스의 빈 시뮬레이션을 사용합니다. 이전 요청을 재전송하지 않았습니다.',true);}}
 catch{notice('현재 세션을 확인하지 못해 이전 대기 기록을 유지합니다.',true);}
});
window.addEventListener('storage',event=>{if(event.key===storageKey){readPending();invalidatePaymentPreview();paymentNeedsRefresh=true;fence();}});
let readinessData, scenarioData, scenarioEpoch=0;
function renderReadiness(){
 if(!readinessData)return;
 const selectedStatus=$('readiness-filter').value;
 const names={AVAILABLE_LOCAL:'현재 로컬 사용 가능',DECISION_REQUIRED:'상품 정책 결정 필요',UPSTREAM_REQUIRED:'외부 구현 선행 필요',NOT_AUTHORIZED:'운영 승인 없음'};
 const visible=readinessData.groups.filter(g=>selectedStatus==='all'||g.status===selectedStatus);
 $('capabilities').replaceChildren(...visible.map(group=>{
  const card=document.createElement('article');card.append(textElement('h3',group.title),textElement('span',names[group.status],'status'),textElement('p',group.behavior));
  card.append(textElement('p',`현재 가능: ${group.available.join(' · ')}`));
  if(group.blockers.length){const ul=document.createElement('ul');for(const item of group.blockers)ul.append(textElement('li',item));card.append(ul);}
  card.append(textElement('p',`담당/선행: ${group.owner}`,'owner'),textElement('p',`${group.requirements.join(', ')} · ${group.claim}`));
  const notes=readinessData.requirement_notes||{};for(const id of group.requirements)if(notes[id])card.append(textElement('p',`${id}: ${notes[id]}`,'owner'));return card;
 }));
}
$('readiness-filter').onchange=renderReadiness;
async function loadReadOnlyTools(){
 const [ready,catalogue]=await Promise.all([request('/api/readiness'),request('/api/scenarios')]);
 if(!state||ready.instance_id!==state.instance_id||catalogue.instance_id!==state.instance_id||ready.production_authorized!==false||ready.upstream_binding!=='NOT_BOUND'||catalogue.funds_executed!==false)throw Error('INVALID_READ_ONLY_TOOLS');
 readinessData=ready;renderReadiness();
 $('readiness-integrity').textContent=ready.source_integrity.all_matched?'로컬 참조 파일의 고정 hash가 모두 일치합니다. 실제 SDK·금융 원천·서비스 적합성은 NOT_BOUND입니다.':'참조 파일 hash 불일치가 있습니다. 이 결과를 검증된 소스 또는 연동 적합성으로 사용하지 마세요.';
 for(const item of catalogue.scenarios){const option=textElement('option',item.title);option.value=item.id;$('scenario-select').append(option);}
}
function renderScenarioStep(index){
 const scenario=scenarioData.scenario, step=index===0?null:scenario.steps[index-1];
 const view=step?step.view:scenario.initial;
 $('scenario-step-title').textContent=step?`${index}. ${step.label}`:'0. 청구 인식 · 아직 현금 없음';
 $('scenario-outcome').textContent=step?(step.outcome==='REJECTED'?'예상된 거절':step.duplicate?'중복 · 효과 한 번':'목 기록 수락'):'초기 상태';
 $('scenario-diagnostic').textContent=step?(step.checks.every(c=>c.matched)?`기존 계약의 검사와 일치합니다.${step.error?' 원 코드: '+step.error:''} 실제 자금·작업 중 제안은 바뀌지 않습니다.`:'검사 불일치: 이 시나리오를 통과로 해석하지 마세요.'):'원 청구 액면과 목 현금·환불·회수 의무를 단계별로 비교하세요.';
 $('scenario-obligations').replaceChildren(...view.obligations.map(row=>{const tr=document.createElement('tr');for(const v of [row.payee,...['face','distributed','cancelled_unpaid','outstanding','recovery_due'].map(k=>number(row[k]))])tr.append(textElement('td',v));return tr;}));
 const facts=[['확인 현금 (목)',view.confirmed_cash],['배정된 현금 (목)',view.distributed_cash],['미배정 현금 (목)',view.undistributed_cash],['환불 의무 액면',view.refund_face],['목 취소 수락',view.refund_accepted],['환불 미이행',view.refund_outstanding],['PG 조정 미결',view.pg_adjustment_outstanding],['회수 의무',view.recovery_due],['환불 부담 정책',view.refund_bearer_policy],['은행 반환 종결',String(view.external_return_closed)],['권리 취소',String(view.right_cancelled)]];
 $('scenario-facts').replaceChildren(...facts.flatMap(([label,value])=>[textElement('dt',label),textElement('dd',typeof value==='number'?number(value):value)]));
 $('scenario-json').textContent=JSON.stringify(step||{view,scope:scenario.scope},null,2);
 $('scenario-steps').querySelectorAll('button').forEach((b,i)=>{if(i===index)b.setAttribute('aria-current','step');else b.removeAttribute('aria-current');});
}
$('scenario-select').onchange=async()=>{
 const id=$('scenario-select').value,epoch=++scenarioEpoch;$('scenario-detail').hidden=true;$('scenario-comparison').replaceChildren();
 if(!id){$('scenario-description').textContent='';return;}
 try{
  const response=await request(`/api/scenarios/${encodeURIComponent(id)}`,{current:()=>epoch===scenarioEpoch});
  if(epoch!==scenarioEpoch)return;
  if(response.instance_id!==state.instance_id||response.source_commit!==state.source_commit||response.scenario?.id!==id||response.scenario.workspace_mutated!==false||response.scenario.funds_executed!==false)throw Error('INVALID_SCENARIO');
  scenarioData=response;const sc=response.scenario;$('scenario-description').textContent=sc.description;
  $('scenario-steps').replaceChildren(...['청구 인식',...sc.steps.map(s=>s.label)].map((label,i)=>{const li=document.createElement('li'),b=textElement('button',`${i}. ${label}`);b.onclick=()=>renderScenarioStep(i);li.append(b);return li;}));
  $('scenario-detail').hidden=false;renderScenarioStep(sc.steps.length);
  if(id.startsWith('shortfall-')){
   const otherId=id==='shortfall-platform'?'shortfall-organizer':'shortfall-platform';const other=await request(`/api/scenarios/${otherId}`,{current:()=>epoch===scenarioEpoch});
   if(epoch!==scenarioEpoch)return;
   if(other.instance_id!==response.instance_id||other.source_commit!==response.source_commit||other.scenario?.id!==otherId)throw Error('INVALID_COMPARISON');
   const table=document.createElement('table');table.className='comparison-table';table.append(textElement('caption','고정 시험 순서 비교 · 어느 쪽도 운영 기본 정책이 아닙니다. 잔여 의무 KRW 합성 단위'));
   const head=document.createElement('thead'),tr=document.createElement('tr');for(const title of ['fixture','organizer 잔여','platform 잔여']){const th=textElement('th',title);th.scope='col';tr.append(th);}head.append(tr);table.append(head);
   const body=document.createElement('tbody');for(const data of [sc,other.scenario]){const row=document.createElement('tr');row.append(textElement('td',data.title));for(const payee of ['organizer','platform'])row.append(textElement('td',number(data.final.obligations.find(o=>o.payee===payee).outstanding)));body.append(row);}table.append(body);$('scenario-comparison').append(table);
  }
 }catch{if(epoch===scenarioEpoch){$('scenario-detail').hidden=true;$('scenario-description').textContent='시나리오를 확인하지 못했습니다. 자동 재시도하거나 기존 기록을 변경하지 않습니다.';}}
};
$('preview-draw').onclick=async()=>{
 const originalCase=selected,instance=state?.instance_id,digest=state?.state_digest;
 if(!originalCase)return;
 if(!can('projection:read')){notice(`역할 경계: ${permissionReason('projection:read')}`,true);return;}
 $('preview-draw').disabled=true;
 try{const r=await request(`/api/preview/${encodeURIComponent(originalCase)}?instance_id=${encodeURIComponent(instance)}`,{current:()=>selected===originalCase});
  if(selected!==originalCase||state.instance_id!==instance)return;
  if(r.instance_id!==instance||r.advance_id!==originalCase||r.workspace_mutated!==false||r.write_authorized!==false)throw Error('INVALID_PREVIEW');
  if(r.observed_state_digest!==digest||state.state_digest!==digest){$('preview-result').textContent='조회 중 상태가 바뀌었습니다. 최신 상태를 확인한 뒤 다시 점검하세요. 새 실행을 허용하지 않습니다.';return;}
  $('preview-result').textContent=r.outcome==='WOULD_ACCEPT'?`현재 모형에서는 수락 가능 · ${r.settlement_gate}. 실제 예약은 추가하지 않았으며 다음 명령은 조건을 다시 검사합니다.`:r.outcome==='NOT_APPLICABLE'?'모의 승인 단계에서 인출 조건을 점검할 수 있습니다.':`현재 모형에서 거절: ${r.reason}. 제안과 UNKNOWN 기록은 그대로입니다.`;
 }catch{if(selected===originalCase)$('preview-result').textContent='사전점검 결과를 확인하지 못했습니다. 제안 상태를 바꾸지 않았습니다.';}
 finally{$('preview-draw').disabled=busy||!can('projection:read');}
};
$('role').addEventListener('change',async()=>{
 if(busy&&!refreshInFlight){
  if(state?.auth?.role)$('role').value=state.auth.role;
  return;
 }
 const role=currentRole();rememberRole(role);sessionGeneration++;invalidateRefresh();
 invalidateDeskDiag('역할이 바뀌어 이전 진단 값을 지웠습니다.');
 invalidateInterestTrace('role');
 if(deskOpen())resetDeskView();
 busy=true;fence();
 try{
  if(!await refresh())return;
  notice(`${role} 합성 역할로 상태를 다시 조회했습니다. 루프백 토큰에 묶인 자기선택이며 신원은 NOT_BOUND입니다.`);
 }catch{
  if(state?.auth?.role&&syntheticRoles.includes(state.auth.role))$('role').value=state.auth.role;
  notice('역할 전환 후 상태를 조회하지 못했습니다.',true);
 }finally{fence();}
});
$('export-journal').onclick=async()=>{
 if(busy)return;
 if(!can('export:read')){notice(`역할 경계: ${permissionReason('export:read')}`,true);return;}
 busy=true;fence();
 try{
  const data=await request('/api/export');
  const durableOk=data.durable===false||data.durable==='LOCAL_FILE_WORKSPACE';
  if(data.format!=='KIX_CAPITAL_SIMULATION_V1'||data.replay_matched!==true||data.funds_executed!==false||!durableOk||data.durable!==state.durable)throw Error('INVALID_EXPORT');
  const text=JSON.stringify(data,null,2);
  const pre=$('export-result');
  try{
   const url=URL.createObjectURL(new Blob([text],{type:'application/json'}));
   const link=document.createElement('a');link.href=url;link.download='capital-simulation.json';document.body.append(link);link.click();link.remove();
   setTimeout(()=>URL.revokeObjectURL(url),2000);
   pre.hidden=true;pre.textContent='';
  }catch{pre.hidden=false;pre.textContent=text;}
  notice('저널을 내보냈습니다. 은행 대사·내구 복구·인증 export가 아닙니다.');
 }catch(error){notice(error.knownRejection?`요청 거절: ${errors[error.message]||error.message}`:'내보내기 결과를 확인하지 못했습니다.',true);}
 finally{busy=false;fence();}
};
const retentionSlots={legal_dispute_hold:'UNDETERMINED',business_reconciliation:'UNDETERMINED',retry_support:'DECISION_REQUIRED',memory_residency:'DECISION_REQUIRED',tax_accounting_records:'UNDETERMINED'};
function retentionValid(policy){
 if(!policy||typeof policy!=='object'||Array.isArray(policy))return false;
 const names=Object.keys(retentionSlots);
 const keys=Object.keys(policy);
 if(keys.length!==names.length||names.some(name=>!Object.prototype.hasOwnProperty.call(policy,name)))return false;
 return names.every(name=>{
  const slot=policy[name];
  if(!slot||typeof slot!=='object'||Array.isArray(slot))return false;
  const fields=Object.keys(slot);
  return fields.length===2&&typeof slot.owner==='string'&&slot.owner.length>0&&slot.status===retentionSlots[name];
 });
}
function manifestValid(data,next){
 if(!data||(data.format!=='KIX_CAPITAL_EXPORT_MANIFEST_V2'&&data.format!=='KIX_CAPITAL_EXPORT_MANIFEST_V3')||data.funds_executed!==false||data.label!=='SIMULATED'||data.diagnostic!=='READ_ONLY')return false;
 if(data.stage7_authenticated_export!==false||data.authentication!=='NOT_BOUND'||data.external_key!=='NOT_BOUND'||!retentionValid(data.retention_policy))return false;
 if(data.cursor!==null||data.watermark!==null||data.source_cut!==null||data.timestamps!==null||data.instance_id!==next.instance_id)return false;
 if((data.status!=='COMPLETE'&&data.status!=='INCOMPLETE')||!Array.isArray(data.incomplete_reasons))return false;
 if((data.status==='COMPLETE')!==(data.incomplete_reasons.length===0))return false;
 const names=['journal','receipts','projection','reconciliation','statement','fixtures','source_pin'];
 if(!data.sections||(data.format==='KIX_CAPITAL_EXPORT_MANIFEST_V3')!==Object.prototype.hasOwnProperty.call(data.sections,'overlay'))return false;
 if(data.format==='KIX_CAPITAL_EXPORT_MANIFEST_V3')names.push('overlay');
 if(!data.sections||names.some(name=>!data.sections[name]||typeof data.sections[name].sha256!=='string'||data.sections[name].sha256.length!==64||!data.sections[name].body))return false;
 if(typeof data.content_digest!=='string'||data.content_digest.length!==64)return false;
 const signature=data.signature;
 if(!signature||signature.port!=='SignaturePort'||signature.authentication!=='NOT_BOUND'||Object.prototype.hasOwnProperty.call(signature,'key'))return false;
 if(signature.status==='NOT_BOUND'&&(signature.value!==null||signature.label!=='NOT_BOUND'))return false;
 if(signature.status==='DEV_ONLY'&&(signature.label!=='DEV_ONLY'||signature.purpose!=='INTEGRITY_ONLY'||typeof signature.value!=='string'||signature.value.length!==64))return false;
 if(signature.status!=='NOT_BOUND'&&signature.status!=='DEV_ONLY')return false;
 const gaps=Array.isArray(data.not_bound)?data.not_bound:[];
 return ['cursor','watermark','source_cut'].every(id=>gaps.some(row=>row.id===id&&row.status==='NOT_BOUND'&&row.value===null));
}
function dossierValid(body,s,id){
 return body?.format==='KIX_CAPITAL_CASE_DOSSIER_V1'&&body.label==='SIMULATED'&&body.mode==='READ_ONLY_CASE_DOSSIER'
  &&body.instance_id===s?.instance_id&&body.advance_id===id&&body.case?.advance_id===id
  &&body.funds_executed===false&&body.workspace_mutated===false&&body.write_authorized===false
  &&Number.isInteger(body.sim_day)&&body.clock_source==='SIM_LOGICAL_CLOCK'
  &&['BOUND','PARTIAL','NOT_BOUND'].includes(body.terms_status)
  &&/^[0-9a-f]{64}$/.test(body.cut?.state_digest)&&body.observed_state_digest===body.cut.state_digest
  &&/^[0-9a-f]{64}$/.test(body.cut?.overlay_state_digest)&&/^[0-9a-f]{64}$/.test(body.cut?.fixtures_digest)
  &&Array.isArray(body.receipt_chain?.journal)&&Array.isArray(body.overlay_rows?.entries)
  &&Array.isArray(body.settlement_evidence?.rows)&&body.settlement_evidence.label==='READ_ONLY_FIXTURE'
  &&['ledger_row','allocation_quote','margin_status','covenant_status','terms_line','underwriting'].every(key=>body[key]&&typeof body[key]==='object')
  &&/^[0-9a-f]{64}$/.test(body.dossier_digest);
}
$('desk-dossier').onclick=async()=>{
 if(busy||!can('projection:read')||!selected)return;
 const id=selected,s=state,note=$('desk-dossier-note'),pre=$('desk-dossier-result');
 busy=true;fence();$('desk-dossier').disabled=true;note.textContent='dossier 조회 중 · SIMULATED';pre.hidden=true;pre.textContent='';
 try{
  const body=await request(`/api/cases/${encodeURIComponent(id)}/dossier?instance_id=${encodeURIComponent(s.instance_id)}`);
  if(selected!==id||state.instance_id!==s.instance_id||!dossierValid(body,s,id))throw Error('INVALID_DOSSIER');
  const text=JSON.stringify(body,null,2);
  try{
   const url=URL.createObjectURL(new Blob([text],{type:'application/json'}));
   const link=document.createElement('a');link.href=url;link.download=`capital-dossier-${id}.json`;document.body.append(link);link.click();link.remove();
   setTimeout(()=>URL.revokeObjectURL(url),2000);
  }catch{pre.hidden=false;pre.textContent=text;}
  note.textContent=`SIMULATED · read-only · sim_day=${body.sim_day} · dossier_digest=${body.dossier_digest} · ${body.terms_status} · ${body.terms_reason??'rule evaluation copied for audit; not a decision by the reader'}`;
 }catch(error){note.textContent=`dossier 조회 실패 · ${error.message}`;}
 finally{busy=false;fence();renderDesk();}
};
$('export-manifest').onclick=async()=>{
 if(busy)return;
 if(!can('export:read')){notice(`역할 경계: ${permissionReason('export:read')}`,true);return;}
 busy=true;fence();
 try{
  const data=await request('/api/export/manifest');
  if(!manifestValid(data,state))throw Error('INVALID_EXPORT');
  const text=JSON.stringify(data,null,2);
  const pre=$('export-result');
  try{
   const url=URL.createObjectURL(new Blob([text],{type:'application/json'}));
   const link=document.createElement('a');link.href=url;link.download='capital-export-manifest.json';document.body.append(link);link.click();link.remove();
   setTimeout(()=>URL.revokeObjectURL(url),2000);
   pre.hidden=true;pre.textContent='';
  }catch{pre.hidden=false;pre.textContent=text;}
  notice('매니페스트를 저장했습니다. 섹션 해시와 서명은 python3 -m capital.verify 로 확인합니다. stage7 인증 export가 아니며, 공유 HMAC은 무결성만이고 인증이 아닙니다.');
 }catch(error){notice(error.knownRejection?`요청 거절: ${errors[error.message]||error.message}`:'매니페스트를 확인하지 못했습니다. stage7 인증 export로 저장하지 않습니다.',true);}
 finally{busy=false;fence();}
};
$('reconcile-readonly').onclick=async()=>{
 if(busy)return;
 if(!can('reconciliation:read')){notice(`역할 경계: ${permissionReason('reconciliation:read')}`,true);return;}
 busy=true;fence();
 try{
  const data=await request('/api/reconciliation');
  if(!reconValid(data,state))throw Error('INVALID_RECONCILIATION');
  renderReconciliation({report:data});
  notice('읽기 전용 대사 예외입니다. 은행 대사가 아니며 영수증을 만들지 않습니다.');
 }catch(error){$('reconciliation-result').textContent='';notice(error.knownRejection?`요청 거절: ${errors[error.message]||error.message}`:'재생 조회를 확인하지 못했습니다.',true);}
 finally{busy=false;fence();}
};
for(const id of ['terms-draw-day','terms-as-of-day','terms-settlement-day'])$(id).addEventListener('change',()=>{if(state){void loadCaseTerms();void loadCaseSetoff();void reloadPortfolio();}});
$('underwrite-sim-day').addEventListener('change',()=>{if(state)void loadCaseUnderwrite();});
for(const id of ['uw-fixture','uw-amount','uw-sim-day'])$(id).addEventListener('change',()=>{if(state)void loadCandidateUnderwrite();});
let startupGeneration=0;
try{const stored=sessionStorage.getItem(roleStorageKey);if(syntheticRoles.includes(stored))$('role').value=stored;}catch{}
readPending();fence();refresh().then(async active=>{if(!active){await refreshDone;if(!state)return;}startupGeneration=refreshGeneration;await loadReadOnlyTools();if(startupGeneration!==refreshGeneration)return;if(state.workspace&&state.workspace.status!=='ACTIVE')notice(`작업공간을 사용할 수 없습니다 (${state.workspace.status}). 쓰기를 차단했습니다. 빈 시뮬레이션으로 덮어쓰지 않습니다.`,true);else if(!pending&&!storageBlocked)notice('합성 데이터로 시작하세요. 실제 자금 이동과 개인 신용판정은 수행하지 않습니다.');}).catch(()=>{if(startupGeneration&&startupGeneration!==refreshGeneration)return;storageBlocked=true;notice('로컬 서버에 연결할 수 없습니다. 연결을 확인한 후 새로고침하세요.',true);}).finally(()=>{fence();});
