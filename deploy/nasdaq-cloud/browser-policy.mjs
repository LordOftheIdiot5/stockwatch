export const REVISION="navigation-timeout-v3";
export function permit(prior){
 // One corrected-version attempt for the diagnosed v2 navigation timeout.
 // No retry on access denials, quota errors, or a v3 failure. Preserve the
 // preflight receipt so an interrupted attempt cannot repeat automatically.
 if(!prior?.paused)return true;
 return prior.revision==="browser-422-v2"&&prior.status==="navigation_timeout"&&prior.stage==="navigation"&&prior.completed===0&&prior.portalHttp===undefined;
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
 if(Number.isInteger(body?.errors?.[0]?.code))out.browserErrorCode=body.errors[0].code;
 // Keep only categories, never upstream message/URL/headers.
 const message=String(body?.errors?.[0]?.message||"");
 if(/timeout|timed out/i.test(message))out.errorKind="timeout";
 else if(/not supported|unsupported|not implemented/i.test(message))out.errorKind="unsupported";
 else if(/syntax|unexpected identifier|compile/i.test(message))out.errorKind="compile";
 else if(message)out.errorKind="exception";
 return out;
}
