export const REVISION="navigation-network-v4";
// Allow-listed navigation network categories reported by the v4 script.
export const NETWORK=["request_not_seen","request_pending","response_received","failed_dns","failed_connection","failed_timeout","failed_tls","failed_blocked","failed_aborted","failed_other"];
function diagnosedNavigationTimeout(prior,revision){
 return prior?.paused===true&&prior.revision===revision&&prior.status==="navigation_timeout"&&prior.stage==="navigation"&&prior.completed===0&&prior.portalHttp===undefined;
}
export function permit(prior,connectivity=null){
 // One corrected-version attempt per diagnosed navigation timeout.
 // No retry on access denials, quota errors, or a v4 failure. Preserve the
 // preflight receipt so an interrupted attempt cannot repeat automatically.
 if(!prior?.paused)return true;
 if(diagnosedNavigationTimeout(prior,"browser-422-v2"))return true;
 // v4 canary: only after the v3 timeout AND the Worker's own bounded HEAD probe
 // for that exact pause reached the portal (HTTP 200). Same 35 s navigation
 // limit; the attempt only adds a categorised network diagnostic.
 return diagnosedNavigationTimeout(prior,"navigation-timeout-v3")&&typeof prior.checkedAt==="string"
  &&connectivity?.status==="http_reachable"&&connectivity.httpStatus===200&&connectivity.priorCheckedAt===prior.checkedAt;
}
export function browserFailure(body,httpStatus){
 const r=body?.result;
 const stages=["navigation","report_list","report_control","download_event","download_stream"];
 const stage=stages.includes(r?.stage)?r.stage:null;
 const permitted=["portal_unavailable","insufficient_reports","unexpected_navigation","ambiguous_report","unexpected_download","download_stream_unsupported","download_stream_unavailable","download_limit"];
 let status=httpStatus===200?"browser_result_invalid":"browser_http_"+httpStatus;
 if(httpStatus===200&&(permitted.includes(r?.status)||stages.some(s=>["timeout","type_error","unsupported","exception"].some(k=>r?.status===s+"_"+k))))status=r.status;
 const out={status};
 if(stage)out.stage=stage;
 if(Number.isInteger(r?.completed)&&r.completed>=0&&r.completed<=5)out.completed=r.completed;
 if(Number.isInteger(r?.httpStatus)&&r.httpStatus>=100&&r.httpStatus<=599)out.portalHttp=r.httpStatus;
 if(NETWORK.includes(r?.network))out.network=r.network;
 if(Number.isInteger(body?.errors?.[0]?.code))out.browserErrorCode=body.errors[0].code;
 // Keep only categories, never upstream message/URL/headers.
 const message=String(body?.errors?.[0]?.message||"");
 if(/timeout|timed out/i.test(message))out.errorKind="timeout";
 else if(/not supported|unsupported|not implemented/i.test(message))out.errorKind="unsupported";
 else if(/syntax|unexpected identifier|compile/i.test(message))out.errorKind="compile";
 else if(message)out.errorKind="exception";
 return out;
}
