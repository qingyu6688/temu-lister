import { ImageBrokenIcon } from "@phosphor-icons/react";
import { useEffect, useState } from "react";

import { getThumb, type ImageKind, type ThumbSize } from "@/api/images";
import { useProductStore } from "@/stores/products";
import { cn } from "@/utils/cn";

interface ThumbProps {
  kind: ImageKind;
  id: number | null;
  alt: string;
  size?: ThumbSize;
  className?: string;
}

export function Thumb({ kind, id, alt, size = "small", className }: ThumbProps) {
  const revision = useProductStore((state) => state.thumbRevision);
  return (
    <span className={cn("block shrink-0 overflow-hidden bg-canvas", className)}>
      {id !== null && (
        <ThumbImage
          key={`${kind}-${id}-${size}-${revision}`}
          kind={kind}
          id={id}
          size={size}
          alt={alt}
        />
      )}
    </span>
  );
}

interface ThumbImageProps {
  kind: ImageKind;
  id: number;
  size: ThumbSize;
  alt: string;
}

function ThumbImage({ kind, id, size, alt }: ThumbImageProps) {
  const [url, setUrl] = useState("");
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let active = true;
    getThumb(kind, id, size).then(
      (value) => active && setUrl(value),
      () => active && setFailed(true),
    );
    return () => {
      active = false;
    };
  }, [kind, id, size]);

  if (failed) {
    return (
      <span className="grid size-full place-items-center text-muted" title="图片读取失败">
        <ImageBrokenIcon size={18} />
      </span>
    );
  }
  if (!url) return <span className="block size-full animate-pulse bg-line" />;
  return <img src={url} alt={alt} draggable={false} className="size-full object-cover" />;
}
