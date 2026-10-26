fetch('/batch-review/panel.html').then(r=>r.text()).then(html=>{const root=document.getElementById('batch-review-root');root.innerHTML=html;return window.initBatchReview(root)});
