(() => {
  const links=[...document.querySelectorAll('#clips a')];
  if (!links.length || !document.querySelector('#scene canvas,canvas#scene')) return;
  const report=()=>parent.postMessage({type:'reel.goal',goal:links.findIndex(a=>a.classList.contains('active'))},'*');
  window.addEventListener('message',e=>{
    if(e.source!==parent || e.data?.type!=='reel.choose') return;
    if(e.data.shared) {
      for(const el of document.querySelectorAll('#clips,#goal-menu')) el.style.display='none';
      dispatchEvent(new Event('resize'));
    }
    const link=links[e.data.goal];
    if(!Number.isInteger(e.data.goal) || !link) return;
    if(location.hash!==link.hash) location.replace(link.hash);
    else if(e.data.replay) dispatchEvent(new Event('hashchange'));
  });
  window.addEventListener('hashchange',report);
  parent.postMessage({type:'reel.ready',count:links.length},'*');
})();
