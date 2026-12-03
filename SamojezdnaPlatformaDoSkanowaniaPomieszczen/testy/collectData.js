// ten kod należy wkleić w konsoli przeglądarki, aby przechwycić gniazdo WebSocket i zapisać logi w formacie CSV

(() => {
  const log = [];
  const t0 = performance.now();
  const hooked = new WeakSet();
  const now = () => (performance.now() - t0).toFixed(1);
  const origSend = WebSocket.prototype.send;

  WebSocket.prototype.send = function (data) {
    if (!hooked.has(this)) {
      hooked.add(this);
      this.addEventListener('message', (e) => {
        if (typeof e.data !== 'string') return;
        e.data.split('\n').map(s => s.trim()).filter(Boolean)
          .forEach(line => log.push([now(), 'RX', line]));
      });
      console.log('[log] gniazdo przechwycone');
    }
    log.push([now(), 'TX', String(data).trim()]);
    return origSend.call(this, data);
  };

  window.logMark = (txt) => { log.push([now(), 'MARK', txt]); console.log('[log] MARK', txt); };
  window.logClear = () => { log.length = 0; console.log('[log] wyczyszczono'); };
  window.logCount = () => log.length;
  window.logCsv = () => 't_ms;kier;linia\n' + log.map(r => r.join(';')).join('\n');
  window.logSave = (name = 'log') => {
    const csv = window.logCsv();
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([csv], { type: 'text/csv' }));
    a.download = name + '.csv';
    a.click();
    console.log('[log] zapisano', log.length, 'wierszy');
  };
  console.log('[log] gotowe – kliknij dowolny przycisk, aby przechwycić gniazdo');
})();