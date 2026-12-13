if (!matchMedia('(prefers-reduced-motion: reduce)').matches && window.Motion) {
  const { animate, stagger } = window.Motion
  const heading = document.querySelector('h1')
  const letters = Array.from(heading.textContent, (letter) => {
    const span = document.createElement('span')
    span.textContent = letter
    span.setAttribute('aria-hidden', 'true')
    return span
  })
  heading.replaceChildren(...letters)

  const ease = [0.16, 1, 0.3, 1]
  animate('img', { scale: [0.8, 1], opacity: [0.35, 1] }, { duration: 1, ease })
  animate(letters, { y: ['0.32em', '0em'], opacity: [0, 1] }, {
    delay: stagger(0.1, { startDelay: 0.15 }), duration: 0.85, ease,
  })
  animate(letters, { color: ['#eef3f6', '#8ed3e7', '#eef3f6'] }, {
    delay: stagger(0.11, { startDelay: 1.1 }), duration: 0.9, repeat: Infinity, repeatDelay: 2.1,
  })
  animate('#pulse', { strokeDashoffset: [0.2, -1] }, {
    duration: 2.8, ease: 'linear', repeat: Infinity, repeatDelay: 0.2,
  })
}
