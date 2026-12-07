/**
 * Poll /api/status/{jobId} every 2s, update progress bar, redirect on complete.
 */
function pollStatus(jobId) {
    var fill = document.getElementById('progress-fill');
    var msg = document.getElementById('status-message');
    var pct = document.getElementById('status-pct');

    function tick() {
        fetch('/api/status/' + jobId)
            .then(function(r) { return r.json(); })
            .then(function(data) {
                if (fill) fill.style.width = data.progress + '%';
                if (msg) msg.textContent = data.message || '';
                if (pct) pct.textContent = data.progress + '%';

                if (data.status === 'complete') {
                    window.location.href = '/results/' + jobId;
                } else if (data.status === 'error') {
                    if (msg) msg.textContent = 'Error: ' + data.message;
                    if (pct) pct.textContent = '';
                } else {
                    setTimeout(tick, 2000);
                }
            })
            .catch(function() {
                setTimeout(tick, 3000);
            });
    }
    tick();
}
