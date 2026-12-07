// WortRadar – minimales JS. Einziger Zweck: Wörter im Text antippen, um
// grün<->rot umzuschalten (kenne ich / kenne ich nicht), ohne Seiten-Reload.
// Alle Vorkommen eines Wortes (gleiche lemma_id) bekommen immer dieselbe Farbe.
function setKnown(lid, known) {
  document.querySelectorAll(`.w[data-lid="${CSS.escape(String(lid))}"]`).forEach((el) => {
    el.classList.toggle('known', known);
    el.classList.toggle('unknown', !known);
  });
}

document.addEventListener('click', async (e) => {
  const w = e.target.closest('.w[data-lid]');
  if (!w) return;
  const lid = w.getAttribute('data-lid');
  const wasKnown = w.classList.contains('known');
  const wantKnown = !wasKnown;
  // Sofortiges optisches Feedback (optimistisch) – an ALLEN Stellen, an denen das Wort vorkommt
  setKnown(lid, wantKnown);
  try {
    const res = await fetch(`/word/${lid}/toggle`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ known: wantKnown }),
    });
    if (!res.ok) throw new Error('toggle failed');
  } catch (err) {
    // Bei Fehler zurückdrehen
    setKnown(lid, wasKnown);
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
    ids.forEach((id) => setKnown(id, false));   // alle Vorkommen der markierten Wörter, auch außerhalb der Auswahl
    window.getSelection().removeAllRanges();
    markBtn.style.display = 'none';
  }
});
