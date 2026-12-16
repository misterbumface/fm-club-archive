(() => {
  if(window.reelTheatreInstalled)return;
  window.reelTheatreInstalled=true;
  const rules=document.createElement('style');
  rules.textContent=`
    html:has(iframe.reel-theatre){overflow:hidden}
    iframe.reel-theatre{position:fixed!important;inset:0!important;margin:auto!important;
      width:96vw!important;max-width:none!important;height:94vh!important;height:94dvh!important;
      max-height:none!important;border:0!important;padding:0!important;z-index:2147483646!important;
      box-shadow:0 0 0 100vmax #03070be8;background:#101b22}
    iframe.reel-theatre::backdrop{background:transparent}
  `;
  document.head.append(rules);
  function toggle(frame,on){
    if(on&&!frame.classList.contains('reel-theatre')){
      if(frame.showPopover&&!document.fullscreenElement){
        frame.setAttribute('popover','manual');
        try{frame.showPopover()}catch{frame.removeAttribute('popover')}
      }
      frame.classList.add('reel-theatre');
      frame.focus({preventScroll:true});
    }else if(!on){
      if(frame.hasAttribute('popover')){
        frame.hidePopover();
        frame.removeAttribute('popover');
      }
      frame.classList.remove('reel-theatre');
    }
    frame.contentWindow.postMessage({type:'reel.theatreState',on},'*');
  }
  window.addEventListener('message',e=>{
    if(e.data?.type!=='reel.theatre'||typeof e.data.on!=='boolean')return;
    const frame=[...document.querySelectorAll('.gm-stage iframe,.ws-reel iframe')].find(f=>f.contentWindow===e.source);
    if(frame)toggle(frame,e.data.on);
  });
  document.addEventListener('keydown',e=>{
    const current=document.querySelector('iframe.reel-theatre');
    if(current&&e.key==='Escape')toggle(current,false);
  });
})();
