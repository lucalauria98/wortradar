// WortRadar – minimales JS. Einziger Zweck: Wörter im Text antippen, um
// grün<->rot umzuschalten (kenne ich / kenne ich nicht), ohne Seiten-Reload.
document.addEventListener('click', async (e) => {
  const w = e.target.closest('.w[data-lid]');
  if (!w) return;
  const lid = w.getAttribute('data-lid');
  const wasKnown = w.classList.contains('known');
  // Sofortiges optisches Feedback (optimistisch)
  w.classList.toggle('known');
  w.classList.toggle('unknown');
  try {
    const res = await fetch(`/word/${lid}/toggle`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ was_known: wasKnown }),
    });
    if (!res.ok) throw new Error('toggle failed');
  } catch (err) {
    // Bei Fehler zurückdrehen
    w.classList.toggle('known');
    w.classList.toggle('unknown');
  }
});
