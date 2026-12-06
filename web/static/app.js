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

// Passage markieren → „❓ kenne ich nicht“ (aus der früheren Streamlit-Komponente)
const markBtn = document.createElement('button');
markBtn.className = 'markbtn';
markBtn.textContent = '❓ kenne ich nicht';
markBtn.style.display = 'none';
document.body.appendChild(markBtn);

function selectedWords() {
  const sel = window.getSelection();
  if (!sel || sel.isCollapsed) return [];
  return [...document.querySelectorAll('.doc .w[data-lid]')].filter((el) => sel.containsNode(el, true));
}

document.addEventListener('selectionchange', () => {
  const words = selectedWords();
  if (!words.length) { markBtn.style.display = 'none'; return; }
  const r = window.getSelection().getRangeAt(0).getBoundingClientRect();
  markBtn.style.top = `${window.scrollY + r.bottom + 8}px`;
  markBtn.style.left = `${Math.max(8, window.scrollX + r.left)}px`;
  markBtn.style.display = 'block';
});

markBtn.addEventListener('mousedown', (e) => e.preventDefault()); // Auswahl nicht verlieren
markBtn.addEventListener('click', async () => {
  const words = selectedWords();
  const ids = [...new Set(words.map((w) => parseInt(w.getAttribute('data-lid'), 10)))];
  if (!ids.length) return;
  const res = await fetch('/words/unknown', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ lemma_ids: ids }),
  });
  if (res.ok) {
    words.forEach((w) => { w.classList.remove('known'); w.classList.add('unknown'); });
    window.getSelection().removeAllRanges();
    markBtn.style.display = 'none';
  }
});
