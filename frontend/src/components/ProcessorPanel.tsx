interface Props {
  title: string;
  color: string;
  children: React.ReactNode;
}

export function ProcessorPanel({ title, color, children }: Props) {
  return (
    <div className={`border-l-2 ${color} bg-gray-900/80 rounded p-2.5`}>
      <h2 className="text-[10px] font-semibold text-gray-500 uppercase tracking-wider mb-1">
        {title}
      </h2>
      <div className="text-gray-200 text-xs leading-snug">{children}</div>
    </div>
  );
}
