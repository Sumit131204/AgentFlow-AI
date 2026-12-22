import { RotateCw } from "lucide-react";
import { label, type Status } from "./api";
export function Problem({
  error,
  retry,
}: {
  error: string;
  retry?: () => void;
}) {
  return (
    <div role="alert" className="problem">
      {error}{" "}
      {retry && (
        <button onClick={retry}>
          <RotateCw />
          Try again
        </button>
      )}
    </div>
  );
}
export function Loading() {
  return (
    <div role="status" className="skeleton animate-pulse">
      <span className="sr-only">Loading</span>
    </div>
  );
}
export function Badge({ status }: { status: Status }) {
  return (
    <span className={"badge " + status}>
      <i />
      {label(status)}
    </span>
  );
}
