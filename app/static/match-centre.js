(() => {
  const centre = document.querySelector('.match-centre');
  const nav = centre.querySelector('.mc-nav');
  const panels = [...centre.querySelectorAll('[data-panel]')];
  function show(hash, scroll) {
    const target = ['#goal-maps', '#commentary'].includes(hash) ? '#feed' : hash;
    const active = panels.find(p => '#' + p.id === target) || panels[0];
    for (const p of panels) p.hidden = p !== active;
    for (const a of nav.children) {
      if (a.hash === (active.id === 'feed' ? '#commentary' : '#' + active.id)) a.setAttribute('aria-current', 'page');
      else a.removeAttribute('aria-current');
    }
    if (active.id !== 'feed') centre.querySelector('#goal-maps')?.dispatchEvent(new Event('gm-hide'));
    const play = centre.querySelector('.gm-play');
    if (active.id !== 'feed' && play?.textContent.includes('Pause')) play.click();
    if (scroll && nav.getBoundingClientRect().top <= 1) centre.scrollIntoView();
  }
  centre.addEventListener('click', e => {
    const a = e.target.closest('a[href^="#"]');
    if (!a || e.defaultPrevented || e.metaKey || e.ctrlKey || ![...nav.children].some(n => n.hash === a.hash)) return;
    e.preventDefault();
    history.replaceState(null, '', a.hash);
    show(a.hash, true);
    if (!nav.contains(a)) nav.querySelector('[aria-current]').focus({preventScroll:true});
  });
  window.addEventListener('hashchange', () => show(location.hash, false));
  show(location.hash, false);
})();
