/** 与网页标签共用图标，旁边的“上架台”文字已提供应用名称。 */
export function Logo({ className }: { className?: string }) {
  return <img src="/icon.png" alt="" draggable={false} className={className} />;
}
