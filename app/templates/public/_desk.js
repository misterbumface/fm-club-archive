(() => {
  const article=document.querySelector('.desk-copy');
  const plot=article.querySelector('.desk-plot');
  if(plot){
    const events=JSON.parse(plot.querySelector('.desk-events').textContent);
    const [prev,next]=plot.querySelectorAll('button'),svg=plot.querySelector('svg');
    let index=0;
    function inspect(i){
      index=i;
      const e=events[i];
      plot.querySelector('.desk-cursor').setAttribute('transform','translate('+e.x+' 0)');
      plot.querySelector('output').textContent=[e.at,e.name,e.outcome,e.value+' xG'].join(' · ');
      prev.disabled=i===0;next.disabled=i===events.length-1;
    }
    prev.onclick=()=>inspect(index-1);next.onclick=()=>inspect(index+1);
    svg.addEventListener('pointerdown',event=>{
      const rect=svg.getBoundingClientRect(),x=600*(event.clientX-rect.left)/rect.width;
      inspect(events.reduce((k,e,i)=>Math.abs(e.x-x)<Math.abs(events[k].x-x)?i:k,0));
    });
    inspect(events.length-1);
  }
  // Share the commentary player, including the 3D option. Only one replay can run.
  let active,home;
  function restore(){
    if(!active)return;
    const box=document.getElementById('goal-maps');
    active.setAttribute('aria-expanded','false');active.textContent='▶ Watch goal';
    active=null;
    box.dispatchEvent(new Event('gm-hide'));
    const play=box.querySelector('.gm-play');
    if(play.textContent.includes('Pause'))play.click();
    home.replaceWith(box);
  }
  article.querySelectorAll('[data-desk-goal]').forEach(button=>button.onclick=()=>{
    const same=active===button;
    restore();
    if(same)return;
    const box=document.getElementById('goal-maps');
    const goal=box?.querySelector('[data-goal="'+button.dataset.deskGoal+'"]');
    if(!goal)return;
    home=document.createComment('Commentary player');
    box.before(home);
    button.closest('.desk-moment').append(box);
    active=button;button.textContent='Close replay';button.setAttribute('aria-expanded','true');
    goal.click();box.scrollIntoView({block:'nearest'});
  });
  document.addEventListener('click',e=>{
    if(active && e.target.closest('a[href^="#"],.event-goal'))restore();
  },true);
  window.addEventListener('hashchange',restore);
  article.closest('details')?.addEventListener('toggle',e=>{if(!e.target.open)restore()});
})();
