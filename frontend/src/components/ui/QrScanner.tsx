import { cameraErrorMessage, InsecureCameraContext } from "./CameraCapture";
import { t } from "@lingui/core/macro";
import { useEffect, useId, useRef, useState, useSyncExternalStore, type ReactNode } from "react";
import { createPortal } from "react-dom";
import {
  consumePendingRestore,
  focusFirstDialogElement,
  getSnapshot,
  popDialog,
  pushDialog,
  subscribe,
  trapDialogFocus,
} from "./dialogFocus";
// Bundle the wasm binary with our own build (Vite emits it under /assets) instead
// of letting zxing-wasm fetch it from the jsdelivr CDN - the strict app CSP only
// allows connect-src 'self', so the CDN fetch would be blocked and detection would
// silently fail on browsers without a native BarcodeDetector (e.g. desktop Windows).
import zxingWasmUrl from "zxing-wasm/reader/zxing_reader.wasm?url";
import { CameraTorch } from "./CameraTorch";
import { LiveAnnouncer } from "./EmptyState";

type QrScannerProps = {
  /** Return `false` for "not taken" (still busy with the last code): the code is offered again while it stays in view. */
  onScan: (payload: string) => unknown;
  onClose: () => void;
  /** The scanner covers the whole screen, so what the last scan did must be shown inside it. Pass null only when a scan closes the scanner. */
  feedback: ReactNode;
};

// The native BarcodeDetector is not in TypeScript's DOM library yet; this is the slice we use.
type BarcodeDetectorLike = { detect(source: HTMLVideoElement): Promise<{ rawValue: string }[]> };
type BarcodeDetectorConstructor = new (options: { formats: string[] }) => BarcodeDetectorLike;

let zxingReaderPromise: Promise<typeof import("zxing-wasm/reader")> | null = null;
/** How often the reader failed to load in this page; a second failure asks for a reload (line-web-04b r2 F10). */
let zxingReaderFailures = 0;
const loadZxingReader = () => {
  zxingReaderPromise ??= import("zxing-wasm/reader").then((mod) => {
    mod.setZXingModuleOverrides({ locateFile: () => zxingWasmUrl });
    return mod;
  }).catch((error: unknown) => {
    // A failed download is not kept: the next open tries again once the network is back.
    zxingReaderPromise = null;
    zxingReaderFailures += 1;
    throw error;
  });
  return zxingReaderPromise;
};

/** A code must be out of the picture this long before it counts as a new scan. */
const RESCAN_AFTER_MS = 1500;

export default function QrScanner({ onScan, onClose, feedback }: QrScannerProps) {
  const titleId = useId();
  const layerRef = useRef<HTMLDivElement | null>(null);
  const panelRef = useRef<HTMLDivElement | null>(null);
  const tokenRef = useRef<symbol | null>(null);
  const top = useSyncExternalStore(subscribe, getSnapshot);
  const amTop = top === tokenRef.current;
  const amTopRef = useRef(amTop);
  amTopRef.current = amTop;
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const intervalRef = useRef<number | null>(null);
  const detectorRef = useRef<BarcodeDetectorLike | null>(null);
  const nativeFailedRef = useRef(false);
  const onScanRef = useRef(onScan);
  // When each code was last in the picture: a code held in view is sent once, not on every frame.
  const seenRef = useRef(new Map<string, number>());
  const isDetectingRef = useRef(false);
  const [error, setError] = useState("");
  const [ready, setReady] = useState(false);
  const [attempt, setAttempt] = useState(0);

  const stopScanner = () => {
    if (intervalRef.current !== null) {
      window.clearInterval(intervalRef.current);
      intervalRef.current = null;
    }
    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;
    if (videoRef.current) videoRef.current.srcObject = null;
  };

  const emitScan = (value: string) => {
    const payload = value.trim();
    const now = Date.now();
    if (!payload) return;
    const seen = seenRef.current.get(payload);
    seenRef.current.set(payload, now);
    if (seen !== undefined && now - seen < RESCAN_AFTER_MS) return;
    if (onScanRef.current(payload) === false) { seenRef.current.delete(payload); return; }
    try { navigator.vibrate?.(35); } catch { /* Haptics are optional. */ }
  };

  useEffect(() => {
    onScanRef.current = onScan;
  }, [onScan]);
  const closeRef = useRef<() => void>(() => {});
  useEffect(() => {
    const previousFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const token = pushDialog({
      previousFocus,
      getPanel: () => panelRef.current,
      getLayer: () => layerRef.current,
    });
    tokenRef.current = token;
    const panel = panelRef.current;

    const handleKeyDown = (event: KeyboardEvent) => {
      if (!amTopRef.current) return;
      if (event.key === "Escape") closeRef.current();
      if (panel) trapDialogFocus(event, panel);
    };

    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("keydown", handleKeyDown);
      popDialog(token);
      if (tokenRef.current === token) tokenRef.current = null;
    };
  }, []);

  useEffect(() => {
    if (!amTop) return;
    consumePendingRestore(panelRef.current);
    // Initial focus lives HERE, not in the push effect. A dialog that opens while another sits
    // above it renders with `inert` on its layer, and `inert` is only cleared by the re-render
    // that follows becoming topmost -- so focusing from the push effect silently fails, and
    // consumePendingRestore no-ops because nothing was popped. This effect runs post-commit,
    // once `inert` is gone. jsdom implements no `inert` at all, so no unit test can catch this.
    const panel = panelRef.current;
    if (panel && !panel.contains(document.activeElement)) focusFirstDialogElement(panel);
  }, [amTop]);

  useEffect(() => {
    let cancelled = false;

    const detect = async () => {
      const video = videoRef.current;
      if (!video || isDetectingRef.current || video.readyState < HTMLMediaElement.HAVE_CURRENT_DATA) return;
      isDetectingRef.current = true;
      try {
        if ("BarcodeDetector" in window && !nativeFailedRef.current) {
          try {
            const Detector = (window as unknown as { BarcodeDetector: BarcodeDetectorConstructor }).BarcodeDetector;
            detectorRef.current ??= new Detector({ formats: ["qr_code"] });
            const results = await detectorRef.current.detect(video);
            if (!cancelled) emitScan(results[0]?.rawValue ?? "");
          } catch {
            // Native BarcodeDetector exists but can't construct/read qr_code on this
            // browser - stop retrying it and fall through to the zxing-wasm reader.
            nativeFailedRef.current = true;
            detectorRef.current = null;
          }
        } else {
          const { readBarcodesFromImageData } = await loadZxingReader();
          const width = video.videoWidth;
          const height = video.videoHeight;
          if (!width || !height) return;
          const canvas = document.createElement("canvas");
          canvas.width = width;
          canvas.height = height;
          const context = canvas.getContext("2d");
          if (!context) return;
          context.drawImage(video, 0, 0, width, height);
          const imageData = context.getImageData(0, 0, width, height);
          const results = await readBarcodesFromImageData(imageData, { formats: ["QRCode"] });
          if (!cancelled) emitScan(results[0]?.text ?? "");
        }
      } catch (err) {
        if (cancelled) return;
        console.warn("QR scanner failed to read a frame", err);
        setError(zxingReaderFailures > 1 ? t`QR scanner could not start. Reload the page and try again.` : t`QR scanner could not start.`);
        stopScanner();
      } finally {
        isDetectingRef.current = false;
      }
    };

    const getStream = async () => {
      // Secure-context guard: navigator.mediaDevices is undefined over plain HTTP
      // (anything other than localhost / HTTPS), which would otherwise throw an
      // opaque "Cannot read properties of undefined" instead of a clear message.
      if (!navigator.mediaDevices?.getUserMedia) {
        throw new InsecureCameraContext();
      }
      try {
        return await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" } });
      } catch (err) {
        // Desktops with only a front webcam can reject the "environment" preference
        // on some setups - retry with any available camera before giving up.
        if (err instanceof DOMException && (err.name === "OverconstrainedError" || err.name === "NotFoundError")) {
          return await navigator.mediaDevices.getUserMedia({ video: true });
        }
        throw err;
      }
    };

    const start = async () => {
      try {
        const stream = await getStream();
        if (cancelled) {
          stream.getTracks().forEach((track) => track.stop());
          return;
        }
        streamRef.current = stream;
        const video = videoRef.current;
        if (video) {
          video.srcObject = stream;
          // play() can reject (autoplay/AbortError) without meaning the camera failed;
          // the stream is already live, so swallow that rejection.
          try {
            await video.play();
          } catch {
            /* ignore - frames still arrive via the detect() interval */
          }
        }
        if (cancelled) return;
        setReady(true);
        intervalRef.current = window.setInterval(detect, 400);
      } catch (err) {
        if (cancelled) return;
        console.warn("QR scanner failed to open the camera", err);
        setError(cameraErrorMessage(err));
      }
    };

    start();
    return () => {
      cancelled = true;
      stopScanner();
    };
  }, [attempt]);

  const close = () => {
    stopScanner();
    onClose();
  };
  closeRef.current = close;

  return createPortal(
    <div data-replay-block ref={layerRef} inert={!amTop} className="sw-camera-layer fixed inset-0 z-[100] flex items-stretch justify-center bg-scrim/70 sm:items-center sm:p-4" onMouseDown={(event) => { if (event.target === event.currentTarget) close(); }}>
      <div ref={panelRef} role="dialog" aria-modal={amTop ? "true" : undefined} aria-labelledby={titleId} tabIndex={-1} className="sw-camera-panel flex h-dvh w-full flex-col gap-3 overflow-y-auto overscroll-contain bg-panel pt-[max(1rem,env(safe-area-inset-top))] pr-[max(1rem,env(safe-area-inset-right))] pb-[max(1rem,env(safe-area-inset-bottom))] pl-[max(1rem,env(safe-area-inset-left))] shadow-overlay outline-none sm:h-auto sm:max-h-[90dvh] sm:max-w-lg sm:rounded-lg sm:border sm:border-line sm:p-4">
        <h2 id={titleId} className="sr-only">{t`QR scanner`}</h2>
        {/* Its own region inside the aria-modal layer: the layer below is inert, so a scan count sent there is never read. */}
        <LiveAnnouncer independent>{error ? (
          <div className="my-auto grid gap-3 sm:my-0">
            <p className="text-sm text-danger">{error}</p>
            {navigator.mediaDevices ? <button className="desk-button w-full" type="button"
              onClick={() => { setError(""); setReady(false); setAttempt((count) => count + 1); }}>{t`Try again`}</button> : null}
            {/* "Done" had the focus and is gone: this button takes its place (screens-06-r3 F4). */}
            <button className="desk-button w-full" type="button" autoFocus onClick={close}>
              {t`Close`}</button>
          </div>
        ) : (
          <div className="sw-camera flex min-h-0 flex-1 flex-col gap-3 sm:grid sm:flex-none">
            {/* Phones: the viewfinder takes the free height (portrait); tablet and up: a 16:9 preview. */}
            <div className="sw-camera-media relative min-h-0 flex-1 sm:flex-none">
              <video
                ref={videoRef}
                className="h-full min-h-[40dvh] w-full rounded-md bg-surface object-cover sm:aspect-video sm:h-auto sm:min-h-0 sm:max-h-[60dvh]"
                autoPlay
                muted
                playsInline
              />
              {!ready ? (
                <p className="absolute inset-0 grid place-items-center text-sm text-ink">{t`Starting camera...`}</p>
              ) : null}
            </div>
            <p className="text-center text-sm text-muted">{t`Point the camera at a QR code`}</p>
            <CameraTorch stream={streamRef} ready={ready} />
            {feedback}
            <button className="desk-button-primary w-full" type="button" onClick={close}>
              {t`Done`}</button>
          </div>
        )}</LiveAnnouncer>
      </div>
    </div>,
    document.body
  );
}
