const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('vanessaDesktop', Object.freeze({
  get_status: () => ipcRenderer.invoke('vanessa:status'),
  submit_text: text => ipcRenderer.invoke('vanessa:submit-text', String(text ?? '')),
  start_listening: () => ipcRenderer.invoke('vanessa:start-listening'),
  stop_listening: () => ipcRenderer.invoke('vanessa:stop-listening'),
  set_speech_output_active: active => ipcRenderer.invoke('vanessa:speech-output', Boolean(active)),
  synthesize_speech: text => ipcRenderer.invoke('vanessa:synthesize-speech', String(text ?? '')),
  play_kokoro_audio: audio => ipcRenderer.invoke('vanessa:play-kokoro-audio', String(audio ?? '')),
  dashboard: (kind, payload) => ipcRenderer.invoke('vanessa:dashboard', String(kind ?? ''), payload || {}),
}));
