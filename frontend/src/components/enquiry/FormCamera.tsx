import React, { useEffect, useRef, useState } from 'react';
import { Camera, X } from 'lucide-react';
import { Button } from '../ui';

/** Can the camera open inside the page? (needs a secure https address; then the phone never leaves the browser) */
export const inPageCameraWorks = () =>
  typeof window !== 'undefined' && window.isSecureContext && !!navigator.mediaDevices?.getUserMedia;

/**
 * Camera inside the page. Opening the phone's camera app can make Android close the browser
 * ("Unable to complete previous operation due to low memory"); this keeps everything in one tab.
 */
const FormCamera: React.FC<{ onPhoto: (f: File) => void; onClose: () => void; onFail: (msg: string) => void }> = ({ onPhoto, onClose, onFail }) => {
  const video = useRef<HTMLVideoElement>(null);
  const stream = useRef<MediaStream | null>(null);
  const [ready, setReady] = useState(false);
  const fail = useRef(onFail);
  fail.current = onFail;

  useEffect(() => {
    let live = true;
    navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: 'environment' }, width: { ideal: 3840 }, height: { ideal: 2160 } }, audio: false })
      .then(s => {
        if (!live) { s.getTracks().forEach(t => t.stop()); return; }
        stream.current = s;
        if (video.current) { video.current.srcObject = s; video.current.play().then(() => setReady(true)).catch(() => setReady(true)); }
      })
      .catch(() => fail.current('The camera could not open. Allow the camera for this site, or use "Choose from gallery".'));
    return () => { live = false; stream.current?.getTracks().forEach(t => t.stop()); };
  }, []);

  const shoot = () => {
    const v = video.current;
    if (!v || !v.videoWidth) return;
    const c = document.createElement('canvas');
    c.width = v.videoWidth; c.height = v.videoHeight;
    c.getContext('2d')?.drawImage(v, 0, 0);
    c.toBlob(b => {
      stream.current?.getTracks().forEach(t => t.stop());
      if (b) onPhoto(new File([b], 'form.jpg', { type: 'image/jpeg' }));
    }, 'image/jpeg', 0.9);
  };

  return (
    <div className="fixed inset-0 z-[60] flex flex-col bg-black" role="dialog" aria-label="Take photo of the form">
      <video ref={video} playsInline muted className="min-h-0 flex-1 object-contain" />
      <p className="px-4 py-2 text-center text-sm text-white/80">Hold the phone above the form. All four black corner squares must be inside.</p>
      <div className="flex items-center justify-between gap-3 px-4 pb-6 pt-2">
        <Button variant="secondary" icon={<X className="w-4 h-4" />} onClick={onClose}>Cancel</Button>
        <Button size="lg" icon={<Camera className="w-5 h-5" />} disabled={!ready} onClick={shoot}>Take photo</Button>
      </div>
    </div>
  );
};

export default FormCamera;
