import { useEffect, useRef, useState } from 'react'
import { AudioLines, Headphones, Mic, MicOff, PhoneOff, Play, RotateCcw, Volume2 } from 'lucide-react'
import { Room, RoomEvent, Track } from 'livekit-client'

type Phase = 'idle' | 'connecting' | 'connected' | 'ended'
type Line = { id: string; role: 'you' | 'harbor'; text: string; final: boolean }
type SessionDetails = { url: string; token: string; room_name: string }

export default function VoicePanel({ visible, onSessionEnd }: { visible: boolean; onSessionEnd: () => void }) {
  const roomRef = useRef<Room | null>(null)
  const audioRootRef = useRef<HTMLDivElement | null>(null)
  const transcriptEndRef = useRef<HTMLDivElement | null>(null)
  const [phase, setPhase] = useState<Phase>('idle')
  const [agentPresent, setAgentPresent] = useState(false)
  const [muted, setMuted] = useState(false)
  const [speaker, setSpeaker] = useState<'you' | 'harbor' | null>(null)
  const [audioBlocked, setAudioBlocked] = useState(false)
  const [error, setError] = useState('')
  const [lines, setLines] = useState<Line[]>([])
  const [startedAt, setStartedAt] = useState<number | null>(null)
  const [elapsed, setElapsed] = useState(0)

  useEffect(() => {
    if (!startedAt || phase !== 'connected') return
    const interval = window.setInterval(() => setElapsed(Math.floor((Date.now() - startedAt) / 1000)), 1000)
    return () => window.clearInterval(interval)
  }, [startedAt, phase])

  useEffect(() => { transcriptEndRef.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' }) }, [lines])
  useEffect(() => () => { void roomRef.current?.disconnect() }, [])

  const start = async () => {
    if (roomRef.current || phase === 'connecting') return
    setPhase('connecting')
    setError('')
    setLines([])
    setElapsed(0)
    setStartedAt(null)
    setMuted(false)
    setAgentPresent(false)
    setAudioBlocked(false)

    let room: Room | null = null
    try {
      const accessCode = window.sessionStorage.getItem('harbor-access-code')
      const response = await fetch('/api/voice/session', {
        method: 'POST',
        headers: accessCode ? { 'X-Demo-Access': accessCode } : {},
      })
      if (!response.ok) {
        const body = await response.json().catch(() => ({}))
        throw new Error(body.detail || 'Could not start the voice session.')
      }
      const session = await response.json() as SessionDetails
      room = new Room()
      roomRef.current = room
      const currentRoom = room

      room.on(RoomEvent.TrackSubscribed, track => {
        if (track.kind !== Track.Kind.Audio) return
        const element = track.attach()
        element.autoplay = true
        audioRootRef.current?.appendChild(element)
      })
      room.on(RoomEvent.TrackUnsubscribed, track => {
        track.detach().forEach(element => element.remove())
      })
      room.on(RoomEvent.ParticipantConnected, () => setAgentPresent(true))
      room.on(RoomEvent.ParticipantDisconnected, () => setAgentPresent(currentRoom.remoteParticipants.size > 0))
      room.on(RoomEvent.ActiveSpeakersChanged, speakers => {
        setSpeaker(speakers.some(participant => participant.identity === currentRoom.localParticipant.identity)
          ? 'you' : speakers.length > 0 ? 'harbor' : null)
      })
      room.on(RoomEvent.AudioPlaybackStatusChanged, () => setAudioBlocked(!currentRoom.canPlaybackAudio))
      room.on(RoomEvent.Disconnected, () => {
        if (roomRef.current === currentRoom) roomRef.current = null
        audioRootRef.current?.replaceChildren()
        setPhase('ended')
        setAgentPresent(false)
        setSpeaker(null)
        setStartedAt(null)
        onSessionEnd()
      })

      room.registerTextStreamHandler('lk.transcription', async (reader, participantInfo) => {
        const attributes = reader.info.attributes || {}
        const id = attributes['lk.segment_id'] || crypto.randomUUID()
        const final = attributes['lk.transcription_final'] === 'true'
        const role = participantInfo.identity === currentRoom.localParticipant.identity ? 'you' : 'harbor'
        let text = ''
        try {
          for await (const chunk of reader) {
            text += chunk
            setLines(previous => {
              if (previous.some(line => line.id === id && line.final && !final)) return previous
              const next = previous.filter(line => line.id !== id)
              return [...next, { id, role, text, final }]
            })
          }
        } catch {
          // A transcription stream can end when the room disconnects.
        }
      })

      await room.connect(session.url, session.token)
      setAgentPresent(room.remoteParticipants.size > 0)
      await room.localParticipant.setMicrophoneEnabled(true)
      setAudioBlocked(!room.canPlaybackAudio)
      setStartedAt(Date.now())
      setPhase('connected')
    } catch (caught) {
      if (room) await room.disconnect().catch(() => {})
      roomRef.current = null
      setPhase('idle')
      setError(caught instanceof Error ? caught.message : 'Could not connect. Check the agent and try again.')
    }
  }

  const end = async () => {
    const room = roomRef.current
    if (!room) return
    try { await room.localParticipant.setMicrophoneEnabled(false) } catch { /* disconnect still ends the call */ }
    await room.disconnect()
  }

  const toggleMute = async () => {
    const room = roomRef.current
    if (!room) return
    try {
      await room.localParticipant.setMicrophoneEnabled(muted)
      setMuted(!muted)
      setError('')
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Could not change microphone access.')
    }
  }

  const enableSound = async () => {
    try {
      await roomRef.current?.startAudio()
      setAudioBlocked(false)
    } catch { setError('Browser sound is blocked. Check this site’s sound permission and try again.') }
  }

  const clock = `${Math.floor(elapsed / 60).toString().padStart(2, '0')}:${(elapsed % 60).toString().padStart(2, '0')}`
  const connected = phase === 'connected'

  return <section className="voice-page" hidden={!visible}>
    <div className="page-heading"><div><div className="eyebrow">LIVE VOICE DEMO</div><h1>Talk to Harbor</h1><p>Explore Udupi demo properties together, right here in the dashboard.</p></div><span className="section-tag">English · Hindi · Kannada</span></div>
    <div className="voice-layout">
      <div className="voice-main-card">
        <div className="voice-card-top"><span className="voice-brand"><AudioLines size={17} /> HARBOR VOICE</span><span className={`voice-state voice-state-${phase}`}><i />{phase === 'connecting' ? 'Connecting' : connected ? 'Live session' : phase === 'ended' ? 'Session ended' : 'Ready to talk'}</span></div>
        <div className={`voice-orb-stage ${speaker ? `speaking-${speaker}` : ''} ${connected ? 'is-live' : ''}`}><div className="voice-ring ring-outer" /><div className="voice-ring ring-inner" /><div className="voice-orb"><AudioLines size={44} strokeWidth={1.8} /></div></div>
        <h2>{phase === 'connecting' ? 'Connecting to Harbor…' : connected ? speaker === 'harbor' ? 'Harbor is speaking' : speaker === 'you' ? 'Listening to you' : agentPresent ? 'Harbor is listening' : 'Waiting for Harbor' : phase === 'ended' ? 'Conversation complete' : 'Your property assistant is ready'}</h2>
        <p className="voice-helper">{connected ? agentPresent ? 'Ask about sample properties, viewing times, or a callback.' : 'The browser is connected. Start the local agent in dev mode to join this room.' : phase === 'ended' ? 'Start another conversation whenever you’re ready.' : 'Your microphone will turn on after you press Start conversation.'}</p>
        {connected && <div className="voice-timer"><span className="voice-live-dot" /> {clock}</div>}
        <div className="voice-controls">
          {connected ? <><button className={`voice-mute ${muted ? 'is-muted' : ''}`} onClick={toggleMute} aria-label={muted ? 'Unmute microphone' : 'Mute microphone'}>{muted ? <MicOff size={19} /> : <Mic size={19} />}<span>{muted ? 'Unmute' : 'Mute'}</span></button><button className="voice-end" onClick={end}><PhoneOff size={18} /> End conversation</button></> : <button className="voice-start" onClick={start} disabled={phase === 'connecting'}>{phase === 'ended' ? <RotateCcw size={18} /> : <Play size={18} fill="currentColor" />} {phase === 'ended' ? 'Start another conversation' : phase === 'connecting' ? 'Connecting…' : 'Start conversation'}</button>}
        </div>
        {audioBlocked && connected && <button className="voice-sound" onClick={enableSound}><Volume2 size={16} /> Enable sound</button>}
        {error && <div className="voice-error" role="alert">{error}</div>}
        <div ref={audioRootRef} className="voice-audio-root" aria-hidden="true" />
      </div>
      <div className="voice-side">
        <div className="voice-transcript-card"><div className="voice-side-heading"><div><Headphones size={18} /><strong>Live transcript</strong></div><span>{connected ? 'In progress' : 'Your conversation'}</span></div><div className="voice-transcript-list" aria-live="polite">{lines.length === 0 ? <div className="voice-transcript-empty"><AudioLines size={25} /><strong>Words will appear here</strong><span>Start speaking once Harbor joins the session.</span></div> : lines.map(line => <div className={`voice-line voice-line-${line.role} ${line.final ? '' : 'is-interim'}`} key={line.id}><small>{line.role === 'you' ? 'YOU' : 'HARBOR'}</small><p>{line.text}</p></div>)}<div ref={transcriptEndRef} /></div></div>
        <div className="voice-guide-card"><strong>Try asking</strong><p>“Show me a two-bedroom apartment in Manipal under 80 lakh.”</p><p>“When can I view it?”</p><span>All listings and bookings in this demo use sample data.</span></div>
      </div>
    </div>
  </section>
}
