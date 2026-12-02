import { Suspense, lazy, useCallback, useEffect, useRef, useState } from 'react';
import { Mic, MicOff, Send, Volume2, VolumeX, Waves } from 'lucide-react';
import JarvisOrb from './ultron/components/JarvisOrb.tsx';
const LiveDashboard = lazy(() => import('./LiveDashboard.jsx'));

function bridge() { return window.vanessaDesktop || null; }
function reportSpeechOutput(active) {
  try {
    const result = bridge()?.set_speech_output_active?.(Boolean(active));
    result?.catch?.(() => {});
  } catch { /* the UI may be running in preview mode */ }
}

export default function App() {
  const [state, setState] = useState({ status: 'ready', listening: false, messages: [], backend: 'connecting', error: '' });
  const [draft, setDraft] = useState('');
  const [busy, setBusy] = useState(false);
  const [speechEnabled, setSpeechEnabled] = useState(true);
  const [speechActive, setSpeechActive] = useState(false);
  const [speechError, setSpeechError] = useState('');
  const [micBusy, setMicBusy] = useState(false);
  const spoken = useRef(new Set());
  const speechGeneration = useRef(0);
  const audioPlayback = useRef(null);
  const initialized = useRef(false);
  const composer = useRef(null);
  const messages = state.messages || [];

  useEffect(() => {
    let live = true;
    let timer;
    const poll = async () => {
      const api = bridge();
      if (api) {
        try {
          const value = await api.get_status();
          if (live && value) setState(prev => ({ ...prev, ...value }));
        } catch { if (live) setState(prev => ({ ...prev, backend: 'offline' })); }
      } else if (live) setState(prev => ({ ...prev, backend: 'preview' }));
      if (live) timer = setTimeout(poll, 500);
    };
    poll();
    return () => { live = false; clearTimeout(timer); };
  }, []);

  const say = useCallback(async (message, key) => {
    const synth = window.speechSynthesis;
    if (!speechEnabled || !message || spoken.current.has(key)) return;
    spoken.current.add(key);
    const generation = ++speechGeneration.current;
    synth.cancel();
    audioPlayback.current?.pause();
    audioPlayback.current = null;
    reportSpeechOutput(false);
    const api = bridge();
    const sentences = String(message).match(/[^.!?…]+[.!?…]+["'’”)]*|[^.!?…]+$/g)?.map(part => part.trim()).filter(Boolean) || [message];
    let completedLocalSentences = 0;
    let fallbackMessage = message;
    if (api?.synthesize_speech) {
      try {
        setSpeechError('');
        reportSpeechOutput(true);
        setSpeechActive(true);
        let pending = api.synthesize_speech(sentences[0]);
        for (let index = 0; index < sentences.length; index += 1) {
          const result = await pending;
          if (generation !== speechGeneration.current || !speechEnabled) return;
          if (!result?.audio || !result?.mime) {
            throw new Error(result?.error || 'Local speech returned no audio.');
          }
          setSpeechError(`Voice: ${result.engine || 'local'} · ${result.voice || 'configured'}`);
          const nextPending = index + 1 < sentences.length
            ? api.synthesize_speech(sentences[index + 1]) : null;
          if (result.engine === 'Kokoro' && api.play_kokoro_audio) {
            const played = await api.play_kokoro_audio(result.audio);
            if (!played?.played) throw new Error(played?.error || 'Windows did not confirm Kokoro playback.');
            completedLocalSentences = index + 1;
            pending = nextPending;
            continue;
          }
          const player = new Audio(`data:${result.mime};base64,${result.audio}`);
          audioPlayback.current = player;
          player.onplay = () => { if (generation === speechGeneration.current) { setSpeechActive(true); reportSpeechOutput(true); } };
          await new Promise((resolve, reject) => {
            player.onended = resolve;
            player.onerror = () => reject(new Error('Local speech playback failed.'));
            Promise.resolve(player.play()).catch(reject);
          });
          if (generation !== speechGeneration.current || !speechEnabled) return;
          audioPlayback.current = null;
          completedLocalSentences = index + 1;
          pending = nextPending;
        }
        setSpeechActive(false);
        reportSpeechOutput(false);
        return;
      } catch (error) {
        setSpeechError(`Kokoro playback failed: ${error?.message || 'local synthesis error'}`);
        setSpeechActive(false);
        reportSpeechOutput(false);
        fallbackMessage = sentences.slice(completedLocalSentences).join(' ') || message;
      }
    }
    if (!synth) return;
    let voices = synth.getVoices();
    if (!voices.length) {
      await new Promise(resolve => setTimeout(resolve, 1200));
      voices = synth.getVoices();
    }
    if (generation !== speechGeneration.current || !speechEnabled) return;
    const utterance = new SpeechSynthesisUtterance(fallbackMessage);
    const hindi = /[\u0900-\u097f]/.test(fallbackMessage);
    const hindiVoice = hindi && voices.find(v => /^hi(?:-|_)/i.test(v.lang) || /hindi|swara|kalpana/i.test(v.name));
    const femaleVoice = hindiVoice || voices.find(v => /zira/i.test(v.name))
      || voices.find(v => /hazel/i.test(v.name))
      || voices.find(v => /female|woman|heera|priya|veena|serena/i.test(v.name));
    if (!femaleVoice) {
      reportSpeechOutput(false);
      setSpeechError('No configured female voice is installed in Windows.');
      return;
    }
    setSpeechError('');
    utterance.voice = femaleVoice;
    utterance.lang = hindi ? 'hi-IN' : (femaleVoice.lang || 'en-US');
    utterance.rate = hindi ? 0.92 : 0.96;
    utterance.pitch = 1.04;
    utterance.onstart = () => { if (generation === speechGeneration.current) { setSpeechActive(true); reportSpeechOutput(true); } };
    utterance.onend = () => { if (generation === speechGeneration.current) { setSpeechActive(false); reportSpeechOutput(false); } };
    utterance.onerror = () => { if (generation === speechGeneration.current) { setSpeechActive(false); reportSpeechOutput(false); } };
    synth.speak(utterance);
  }, [speechEnabled]);

  useEffect(() => {
    if (!messages.length) return;
    if (!initialized.current) {
      initialized.current = true;
      const latest = messages[messages.length - 1];
      messages.slice(0, -1).forEach((item, i) => spoken.current.add(item.timestamp || `initial-${i}`));
      if (latest.role === 'assistant') say(latest.text, latest.timestamp || 'initial-latest');
      return;
    }
    const lastUser = messages.slice().reverse().find(item => item.role === 'user');
    if (lastUser) {
      const key = lastUser.timestamp || lastUser.text;
      if (!spoken.current.has(`user-${key}`)) {
        spoken.current.add(`user-${key}`);
        speechGeneration.current += 1;
        window.speechSynthesis?.cancel();
        audioPlayback.current?.pause();
        audioPlayback.current = null;
        reportSpeechOutput(false);
        setSpeechActive(false);
      }
    }
    const latest = messages[messages.length - 1];
    if (latest.role === 'assistant') say(latest.text, latest.timestamp || latest.text);
  }, [messages, say]);

  const send = async event => {
    event?.preventDefault();
    const text = draft.trim();
    if (!text || busy) return;
    const api = bridge();
    if (!api) return;
    setDraft('');
    setBusy(true);
    speechGeneration.current += 1;
    window.speechSynthesis?.cancel();
    audioPlayback.current?.pause();
    audioPlayback.current = null;
    reportSpeechOutput(false);
    try {
      const result = await api.submit_text(text);
      if (!result?.accepted) setState(prev => ({ ...prev, error: result?.error || 'Message was not accepted.' }));
      else setState(prev => ({ ...prev, error: '' }));
    } catch { setState(prev => ({ ...prev, backend: 'offline', error: 'Vanessa’s assistant service is offline.' })); }
    finally { setBusy(false); composer.current?.focus(); }
  };

  const toggleMic = async () => {
    const api = bridge();
    if (!api || micBusy) return;
    setMicBusy(true);
    try {
      const result = state.listening ? await api.stop_listening() : await api.start_listening();
      setState(prev => ({ ...prev, listening: Boolean(result?.listening), error: '' }));
      if (!result?.listening) { speechGeneration.current += 1; window.speechSynthesis?.cancel(); audioPlayback.current?.pause(); audioPlayback.current = null; reportSpeechOutput(false); setSpeechActive(false); }
    } catch { setState(prev => ({ ...prev, backend: 'offline', error: 'Microphone control could not reach Vanessa.' })); }
    finally { setMicBusy(false); }
  };

  const latestMessage = messages[messages.length - 1];

  return (
    <main className="vanessa-screen">
      <JarvisOrb />
      {state.dashboard && <Suspense fallback={<div className="ld-overlay">Opening Vanessa module…</div>}><LiveDashboard request={state.dashboard} onClose={() => {
        window.speechSynthesis?.cancel();
        setState(prev => ({ ...prev, dashboard: null }));
        Promise.resolve(bridge()?.dashboard?.('close')).catch(() => {});
      }} /></Suspense>}

      <section className="hud assistant-console" aria-label="Vanessa assistant">
        <div className="console-head"><span><Waves size={14} /> VANESSA LINK</span><i className={state.backend === 'offline' ? 'offline' : 'online'} />{state.backend === 'offline' ? 'OFFLINE' : speechActive ? 'SPEAKING' : state.listening ? 'LISTENING' : 'STANDBY'}</div>
        <div className="console-message" aria-live="polite">
          {latestMessage ? <><span>{latestMessage.role === 'user' ? 'YOU' : 'VANESSA'}</span><p>{latestMessage.text}</p></> : <><span>READY</span><p>Ciao. I’m Vanessa. I’m listening; speak naturally or type a message.</p></>}
          {(state.error || speechError) && <p className="console-error">{state.error || speechError}</p>}
        </div>
        <form className="console-composer" onSubmit={send}>
          <input ref={composer} value={draft} onChange={e => setDraft(e.target.value)} placeholder="Type a message…" aria-label="Type a message to Vanessa" />
          <button type="submit" disabled={!draft.trim() || busy} aria-label="Send message"><Send size={14} /></button>
        </form>
        <div className="console-actions">
          <button className="hud-btn" onClick={toggleMic} disabled={micBusy || state.backend === 'offline'} aria-pressed={Boolean(state.listening)}>
          {state.listening ? <Mic size={13} /> : <MicOff size={13} />}{state.listening ? 'ALWAYS LISTENING' : 'START LISTENING'}
          </button>
          <button className="hud-btn sound-btn" onClick={() => { setSpeechEnabled(value => { if (value) { speechGeneration.current += 1; window.speechSynthesis?.cancel(); audioPlayback.current?.pause(); audioPlayback.current = null; reportSpeechOutput(false); setSpeechActive(false); } return !value; }); }} aria-pressed={speechEnabled}>
            {speechEnabled ? <Volume2 size={13} /> : <VolumeX size={13} />}{speechEnabled ? 'VOICE ON' : 'VOICE OFF'}
          </button>
        </div>
      </section>

      <div className="hud status-line"><span className={`status-led ${speechActive ? 'speaking' : ''}`} />{speechActive ? 'VOICE OUTPUT ACTIVE' : state.error ? 'CHECK ASSISTANT STATUS' : 'LOCAL ASSISTANT CONNECTED'}</div>
    </main>
  );
}
