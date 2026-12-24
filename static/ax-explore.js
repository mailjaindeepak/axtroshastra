// "Other reports" cards (explore_block.py). On click: remember the birth details for the next form,
// tag the link with ix=<from> and send explore_click. On load: fill this form from the last click.
// Pages with their own copy of the restore code read the same sessionStorage key.
(function(){
  var KEY = 'axtro_xreport';
  var IDS = ['f-dd','f-mm','f-yy','f-hh','f-mm2','f-ap','f-place','f-gender','f-name','f-tob','f-approx'];
  function $(id){ return document.getElementById(id); }
  function fire(el){ el.dispatchEvent(new Event('change', {bubbles:true})); }

  document.addEventListener('click', function(e){
    var a = e.target.closest && e.target.closest('a.axx-card');
    if(!a) return;
    var box = a.closest('[data-from]'), from = box.getAttribute('data-from');
    try{
      var d = {}, u = $('unknownTime');
      IDS.forEach(function(id){ var el = $(id); if(el && el.value) d[id] = el.value; });
      if(Object.keys(d).length){
        if(u) d.unknownTime = u.checked;
        if(window.__axCity && d['f-place'] === window.__axCity.label) d.city = window.__axCity;
        sessionStorage.setItem(KEY, JSON.stringify(d));
      }
    }catch(_){}
    try{
      if(window.gtag) gtag('event', 'explore_click', {from_report: from, to_report: a.getAttribute('data-report'),
        placement: box.getAttribute('data-place')});
    }catch(_){}
    a.search = '?ix=' + encodeURIComponent(from);
  });

  try{
    var s = sessionStorage.getItem(KEY);
    if(!s) return;
    sessionStorage.removeItem(KEY);
    var d = JSON.parse(s) || {};
    IDS.forEach(function(id){ var el = $(id); if(el && d[id] != null){ el.value = d[id]; fire(el); } });
    var u = $('unknownTime');
    if(u && d.unknownTime != null){ u.checked = d.unknownTime; fire(u); }
    if(d.city && window.__axApplyCity) window.__axApplyCity(d.city);
  }catch(_){}
})();
