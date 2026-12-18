import { useEffect, useState } from "react";

/** Expose an object URL only while its source is the current blob. */
export function useObjectUrl(blob: Blob | undefined) {
  const [image, setImage] = useState<{ blob: Blob; url: string }>();
  useEffect(() => {
    if (!blob) {
      setImage(undefined);
      return;
    }
    const url = URL.createObjectURL(blob);
    setImage({ blob, url });
    return () => URL.revokeObjectURL(url);
  }, [blob]);
  return image && image.blob === blob ? image.url : undefined;
}
