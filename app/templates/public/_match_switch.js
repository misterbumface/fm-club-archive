  const views=get('.gm-views'), stage=get('.gm-stage'), flat=get('.gm-flat'), broadcast=get('.gm-broadcast');
  const status=get('.gm-status'), expand=get('.gm-expand'), menu=get('.gm-menu'), body=get('.gm-body');
  // Count from the running score, since some goals have no 2D move.
  const clips=goals.map(e=>e.score[0]+e.score[1]-1);
  const shared=clips.length===Number(views.dataset.count) && clips.every((n,i)=>n===i);
  let frame3d=null, ready=false, timeout;
  function showFlat(message=''){
    clearTimeout(timeout);
    if(document.fullscreenElement===box) document.exitFullscreen();
    ready=false; frame3d=null; stage.replaceChildren();
    stage.hidden=true; body.hidden=false; menu.hidden=false; expand.hidden=true;
    flat.setAttribute('aria-pressed','true'); broadcast.setAttribute('aria-pressed','false');
    status.hidden=!message; status.textContent=message;
    draw();
  }
  function sendGoal(replay){
    if(ready) frame3d.contentWindow.postMessage({type:'reel.choose',goal:clips[index],shared,replay},'*');
  }
  function showBroadcast(){
    if(frame3d) return;
    stop();
    flat.setAttribute('aria-pressed','false'); broadcast.setAttribute('aria-pressed','true');
    body.hidden=true; stage.hidden=false; menu.hidden=!shared;
    status.textContent='Loading 3D replay…'; status.hidden=false;
    frame3d=document.createElement('iframe');
    frame3d.title='3D match highlights';
    frame3d.setAttribute('sandbox','allow-scripts');
    frame3d.src=views.dataset.src+'#goal'+(clips[index]+1);
    stage.append(frame3d);
    timeout=setTimeout(()=>showFlat('3D is unavailable. Showing the 2D replay.'),15000);
  }
  window.addEventListener('message',event=>{
    if(!frame3d || event.source!==frame3d.contentWindow) return;
    const data=event.data;
    if(data?.type==='reel.ready' && data.count===Number(views.dataset.count)){
      clearTimeout(timeout); ready=true; status.hidden=true;
      expand.hidden=!document.fullscreenEnabled;
      sendGoal(false);
    }else if(data?.type==='reel.goal' && ready){
      const i=clips.indexOf(data.goal);
      if(i>=0) select(i);
      status.hidden=i>=0;
      status.textContent=i<0?'This goal has no 2D map. Returning to 2D will show the last mapped goal.':'';
    }
  });
  flat.onclick=()=>{
    if(!frame3d)return;
    showFlat();
    // The tactical timeline has its own clock. Restart the selected move
    // at its first recorded action, even after 3D has finished.
    time=0;
    start();
  };
  broadcast.onclick=showBroadcast;
  expand.onclick=()=>document.fullscreenElement===box?document.exitFullscreen():box.requestFullscreen();
  document.addEventListener('fullscreenchange',()=>{expand.textContent=document.fullscreenElement===box?'Exit full screen':'Full screen'});
  box.addEventListener('gm-hide',()=>{if(frame3d)showFlat()});
