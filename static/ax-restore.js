// Win-back link: <funnel page>?rid=<report id> restores that user's saved preview.
// No rid / bad rid / 404 / any error => does nothing. Paid => straight to the report.
(function(){
  try{
    var rid = new URLSearchParams(location.search).get('rid');
    if(!rid || !/^[A-Za-z0-9_-]{8,40}$/.test(rid)) return;
    fetch('/api/report/' + rid).then(function(r){ return r.ok ? r.json() : null; }).then(function(d){
      if(!d) return;
      if(d.paid){ location.replace('/report/' + rid); return; }
      if(!d.teaser || !window.__renderTeaser) return;
      window.REPORT_ID = rid; window.__teaserData = d.teaser;
      window.__axRestored = true; window.__axWho = d.who || {};
      return window.__renderTeaser(d.teaser);
    }).catch(function(){});
  }catch(e){}
})();
