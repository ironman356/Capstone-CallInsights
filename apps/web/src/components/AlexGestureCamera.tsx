import { useEffect, useRef, useState } from "react";
import { Camera, CameraOff } from "lucide-react";

type Gesture = "Open_Palm" | "Pointing_Up" | "Victory" | "Closed_Fist";
type Recognition = { gestures: Array<Array<{ categoryName: string; score: number }>> };
type Recognizer = { recognizeForVideo(video: HTMLVideoElement, timestamp: number): Recognition; close(): void };
type VisionLibrary = {
  FilesetResolver: { forVisionTasks(path: string): Promise<unknown> };
  GestureRecognizer: { createFromOptions(files: unknown, options: object): Promise<Recognizer> };
};

const LABELS: Record<Gesture, string> = {
  Open_Palm: "Open palm: stop Alex",
  Pointing_Up: "Point up: show evidence",
  Victory: "Two fingers: compare approaches",
  Closed_Fist: "Closed fist: listen for a question",
};

export default function AlexGestureCamera({ onGesture }: { onGesture: (gesture: Gesture) => void }) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const callbackRef = useRef(onGesture);
  const [enabled, setEnabled] = useState(false);
  const [status, setStatus] = useState("Camera off");
  const [detected, setDetected] = useState("");
  callbackRef.current = onGesture;

  useEffect(() => {
    if (!enabled) return;
    let cancelled = false;
    let stream: MediaStream | null = null;
    let recognizer: Recognizer | null = null;
    let animation = 0;
    let lastFrame = -1;
    let lastFire = 0;
    let candidate = "";
    let candidateSince = 0;
    let armed = true;

    async function start() {
      try {
        if (!navigator.mediaDevices?.getUserMedia) throw new Error("Camera requires HTTPS or localhost and a supported browser.");
        setStatus("Loading hand tracking…");
        const sdkUrl = "https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.21/+esm";
        const vision = await import(/* @vite-ignore */ sdkUrl) as VisionLibrary;
        const files = await vision.FilesetResolver.forVisionTasks("https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.21/wasm");
        recognizer = await vision.GestureRecognizer.createFromOptions(files, {
          baseOptions: { modelAssetPath: "https://storage.googleapis.com/mediapipe-models/gesture_recognizer/gesture_recognizer/float16/1/gesture_recognizer.task" },
          runningMode: "VIDEO", numHands: 1,
        });
        if (cancelled) { recognizer.close(); return; }
        stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "user" }, audio: false });
        if (cancelled) { stream.getTracks().forEach((track) => track.stop()); return; }
        const video = videoRef.current;
        if (!video) throw new Error("Camera preview unavailable.");
        video.srcObject = stream;
        await video.play();
        if (cancelled) return;
        setStatus("Camera on · hold a gesture briefly to activate");
        const frame = () => {
          if (cancelled || !recognizer) return;
          if (video.readyState >= 2 && video.currentTime !== lastFrame) {
            lastFrame = video.currentTime;
            const now = performance.now();
            const result = recognizer.recognizeForVideo(video, now);
            const top = result.gestures[0]?.[0];
            const name = top && top.score >= 0.7 && top.categoryName in LABELS ? top.categoryName as Gesture : "";
            if (name !== candidate) { candidate = name; candidateSince = now; if (!name) armed = true; }
            setDetected(name ? LABELS[name] : "Show one hand to the camera");
            if (name && armed && now - candidateSince >= 700 && now - lastFire >= 1600) {
              lastFire = now; armed = false; callbackRef.current(name);
            }
          }
          animation = requestAnimationFrame(frame);
        };
        animation = requestAnimationFrame(frame);
      } catch (error) {
        if (!cancelled) setStatus(error instanceof Error ? `Camera or hand tracking unavailable: ${error.message}` : "Camera or hand tracking unavailable.");
        stream?.getTracks().forEach((track) => track.stop());
        recognizer?.close();
      }
    }
    void start();
    return () => {
      cancelled = true;
      cancelAnimationFrame(animation);
      stream?.getTracks().forEach((track) => track.stop());
      recognizer?.close();
    };
  }, [enabled]);

  return <section className="alex-camera" aria-label="Camera gesture controls">
    <div className="alex-camera-header"><div><strong>Camera gestures</strong><p>Hand tracking runs in your browser. Video is not sent to the server.</p></div>
      <button type="button" className="pill" onClick={() => { setEnabled((value) => !value); setStatus(enabled ? "Camera off" : "Starting camera…"); setDetected(""); }}>
        {enabled ? <CameraOff size={16} /> : <Camera size={16} />} {enabled ? "Turn camera off" : "Enable camera"}
      </button></div>
    {enabled ? <video className="alex-camera-video" ref={videoRef} muted playsInline aria-label="Your camera preview" /> : null}
    <p className="alex-camera-status" role="status">{status}{enabled && detected ? ` · ${detected}` : ""}</p>
    <div className="alex-camera-legend">{Object.values(LABELS).map((label) => <span key={label}>{label}</span>)}</div>
    <small>First use downloads the hand-tracking model. Camera access requires HTTPS or localhost. Release your hand between gestures.</small>
  </section>;
}
