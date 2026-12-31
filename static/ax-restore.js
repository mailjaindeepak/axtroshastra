// Win-back link: <funnel page>?rid=<report id> restores that user's saved preview.
// No rid / bad rid / 404 / any error => does nothing. Paid => straight to the report.
(function(){
  // page path -> the report product it sells (same funnels as winback.LINKS). A link opened on the
  // WRONG product's page (hand-edited URL) must not restore: the preview and the price would not match.
  var PRODUCT = {
    '/en/life-blueprint': 'blueprint', '/hi/life-blueprint': 'blueprint',
    '/en/life-blueprint-v2': 'blueprint', '/hi/life-blueprint-v2': 'blueprint',
    '/en/compatibility': 'milan', '/hi/compatibility': 'milan',
    '/en/career-intelligence': 'career_intelligence', '/hi/career-intelligence': 'career_intelligence',
    '/en/career-intelligence-v2': 'career_intelligence_v2', '/en/career-intelligence-v3': 'career_intelligence', '/hi/career-intelligence-v3': 'career_intelligence',
    '/en/career-intelligence-v4': 'career_intelligence', '/hi/career-intelligence-v4': 'career_intelligence',
    '/us/career-intelligence': 'career_intelligence', '/us/career-intelligence-v2': 'career_intelligence',
    '/en/business-growth': 'vyapar', '/hi/business-growth': 'vyapar',
    '/en/marriage': 'marriage', '/hi/marriage': 'marriage',
    '/en/marriage-v2': 'marriage', '/hi/marriage-v2': 'marriage',
    '/en/marriage-v3': 'marriage', '/hi/marriage-v3': 'marriage',
    '/en/annual-report': 'annual_report', '/en/iq-test': 'iq_test'
  };
  try{
    var rid = new URLSearchParams(location.search).get('rid');
    if(!rid || !/^[A-Za-z0-9_-]{8,40}$/.test(rid)) return;
    fetch('/api/report/' + rid).then(function(r){ return r.ok ? r.json() : null; }).then(function(d){
      if(!d) return;
      if(d.paid){ location.replace('/report/' + rid); return; }
      if(!d.teaser || !window.__renderTeaser) return;
      if(window.REPORT_ID) return;   // a slow response must never overwrite a preview the visitor has since made
      var want = PRODUCT[location.pathname.replace(/\/+$/, '')];
      if(want && d.product && d.product !== want) return;   // another product's link: leave the page as it is
      window.REPORT_ID = rid; window.__teaserData = d.teaser;
      window.__axRestored = true; window.__axWho = d.who || {};
      // The phone/email left in this tab by an earlier visitor belong to someone else: Pay must send NONE,
      // so the server keeps the number saved on THIS report (otherwise attach_user re-owns the report).
      window.AX_CONTACT = null;
      try{ sessionStorage.removeItem('axtro_contact'); }catch(e){}
      return window.__renderTeaser(d.teaser);
    }).catch(function(){});
  }catch(e){}
})();
