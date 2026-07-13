import { Search } from "lucide-react";
import { useEffect, useRef } from "react";

export function TaskSearch({
  value,
  onChange,
  focusToken
}: {
  value: string;
  onChange: (value: string) => void;
  focusToken: number;
}) {
  const ref = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (focusToken > 0) ref.current?.focus();
  }, [focusToken]);

  return (
    <label className="search-box">
      <Search size={15} aria-hidden="true" />
      <input ref={ref} value={value} onChange={(event) => onChange(event.target.value)} placeholder="Search tasks" />
    </label>
  );
}
