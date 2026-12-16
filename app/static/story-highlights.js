// Position the group before creating the iframe so moving it never restarts playback.
document.querySelectorAll('.ws-reel-group').forEach(group => {
  const copy = group.nextElementSibling;
  if (!copy?.matches('.body, .ws-copy')) return;
  const paragraphs = copy.querySelectorAll(':scope > p');
  if (paragraphs.length) paragraphs[Math.min(1, paragraphs.length - 1)].after(group);
});

// Allocate WebGL only on demand. Closing the panel releases the entire scene.
document.querySelectorAll('details.ws-reel:not([data-ready])').forEach(panel => {
  panel.dataset.ready = 'true';
  const group = panel.closest('.ws-reel-group');
  panel.querySelector('.reel-size').onclick = () => {
    const wide = group.classList.toggle('wide');
    group.querySelectorAll('.reel-size').forEach(button => {
      button.textContent = wide ? 'Half width' : 'Full width';
      button.setAttribute('aria-pressed', String(wide));
    });
  };
  const mount = () => {
    const frame = panel.querySelector('iframe');
    if (!panel.open) {
      frame?.remove();
    } else if (!frame) {
      document.querySelectorAll('details.ws-reel[open]').forEach(other => {
        if (other !== panel) other.open = false;
      });
      const template = panel.querySelector('template');
      template.after(template.content.cloneNode(true));
    }
  };
  panel.addEventListener('toggle', mount);
  mount();
});
