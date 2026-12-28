/* Client-side watchdog: do not let a cached deployment look like current guidance. */
(function(root){
  'use strict';
  const hour=3600000;
  const time = x => typeof x==='string' && /(?:Z|[+-]\d\d:\d\d)$/.test(x) ? Date.parse(x) : NaN;
  function ffgFresh(issue, now=Date.now()) {
    const t=time(issue); return Number.isFinite(t) && t<=now && now-t<=12*hour;
  }
  function periodFresh(manifest, period, now=Date.now()) {
    if (!manifest || !period || manifest.schema_version!==2 || manifest.status!=='available' || period.status!=='available' || manifest.model!=='REFS' || period.model!=='REFS' || manifest.statistic!=='localized_probability_matched_mean' || period.statistic!==manifest.statistic || manifest.duration_hr!==6 || period.duration_hr!==6) return false;
    const run=time(period.initialization_utc), start=time(period.valid_start_utc), end=time(period.valid_end_utc);
    return Number.isFinite(run) && run<=now && now-run<=18*hour && start>=run && end-start===6*hour && end>now && end<=run+60*hour && period.initialization_utc===manifest.initialization_utc && period.ffg_issue_utc===manifest.ffg_issue_utc && ffgFresh(period.ffg_issue_utc,now) && Number(period.coverage?.matched_cells)>0;
  }
  function matchingArtifact(period, fc){
    const m=fc?.metadata;
    return fc?.type==='FeatureCollection' && Array.isArray(fc.features) && m && m.schema_version===2 && m.status==='available' && ['model','statistic','duration_hr','initialization_utc','valid_start_utc','valid_end_utc','ffg_issue_utc','qpf_source','inventory_sha256'].every(k=>m[k]===period[k]);
  }
  const api={ffgFresh,periodFresh,matchingArtifact};
  if(typeof module!=='undefined')module.exports=api;else root.FloodFreshness=api;
})(typeof window!=='undefined'?window:globalThis);
