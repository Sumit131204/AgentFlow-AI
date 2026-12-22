import {
  useEffect,
  useState,
  useCallback,
  useLayoutEffect,
  useRef,
} from "react";
import {
  Layers,
  History,
  Plus,
  PanelLeft,
  ChevronRight,
  RotateCw,
  Monitor,
  X,
} from "lucide-react";
import { History as Runs } from "./History";
import { Details } from "./Details";
import { NewRun } from "./NewRun";
function Connection({ ready }: { ready: () => void }) {
  const [status, change] = useState("checking");
  useEffect(() => {
    if (status !== "checking") return;
    const c = new AbortController();
    const timer = setTimeout(() => c.abort(), 5000);
    let active = true;
    async function check() {
      try {
        const response = await fetch("/health/ready", {
          signal: c.signal,
          cache: "no-store",
        });
        const data = await response.json();
        if (!response.ok || data.status !== "ok" || data.database !== "ok")
          throw Error();
        if (active) {
          change("ready");
          ready();
        }
      } catch {
        if (active) change("offline");
      } finally {
        clearTimeout(timer);
      }
    }
    void check();
    return () => {
      active = false;
      c.abort();
      clearTimeout(timer);
    };
  }, [status, ready]);
  return (
    <div className="connection">
      <span role="status" className={status}>
        <i />
        {status === "checking"
          ? "Checking connection…"
          : status === "ready"
            ? "API and database connected"
            : "Unable to confirm API and database connection"}
      </span>
      <button
        className="icon"
        title="Check again"
        aria-label="Check again"
        disabled={status === "checking"}
        onClick={() => change("checking")}
      >
        <RotateCw />
      </button>
    </div>
  );
}
function useRoute() {
  const [route, set] = useState(location.hash || "#/new");
  useEffect(() => {
    const update = () => {
      set(location.hash || "#/new");
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, []);
  return route;
}
export function App() {
  const route = useRoute();
  const [loaded, enable] = useState(false);
  const [media] = useState(() => window.matchMedia?.("(max-width: 800px)"));
  const [mobile, setMobile] = useState(media?.matches ?? false);
  const [collapsed, toggle] = useState(mobile);
  const drawerOpen = mobile && !collapsed;
  const opener = useRef<HTMLButtonElement>(null);
  const sidebar = useRef<HTMLElement>(null);
  const wasOpen = useRef(false);
  useEffect(() => {
    if (!media) return;
    const resize = () => {
      setMobile(media.matches);
      toggle(media.matches);
    };
    media.addEventListener("change", resize);
    return () => media.removeEventListener("change", resize);
  }, [media]);
  useLayoutEffect(() => {
    if (drawerOpen)
      sidebar.current?.querySelector<HTMLAnchorElement>("nav a")?.focus();
    else if (wasOpen.current) opener.current?.focus();
    wasOpen.current = drawerOpen;
  }, [drawerOpen]);
  const ready = useCallback(() => enable(true), []);
  const history = route.startsWith("#/history");
  const id = route.match(/^#\/runs\/([a-f0-9-]{36})$/)?.[1];
  const close = () => {
    if (drawerOpen) toggle(true);
  };
  return (
    <div className={"shell " + (collapsed ? "collapsed" : "")}>
      <aside
        id="sidebar"
        ref={sidebar}
        role={drawerOpen ? "dialog" : undefined}
        aria-modal={drawerOpen || undefined}
        aria-label="Workspace navigation"
        onKeyDown={(e) => {
          if (!drawerOpen) return;
          if (e.key === "Escape") close();
          if (e.key !== "Tab") return;
          const items =
            e.currentTarget.querySelectorAll<HTMLElement>("a[href],button");
          const first = items[0],
            last = items[items.length - 1];
          if (e.target === (e.shiftKey ? first : last)) {
            e.preventDefault();
            (e.shiftKey ? last : first).focus();
          }
        }}
      >
        <a href="#/new" className="brand" onClick={close}>
          <span>
            <Layers />
          </span>
          AgentFlow <b>AI</b>
        </a>
        {drawerOpen && (
          <button
            className="icon absolute right-2 top-5"
            aria-label="Close navigation"
            onClick={close}
          >
            <X />
          </button>
        )}
        <div className="eyebrow">Workspace</div>
        <nav>
          <a
            href="#/new"
            aria-current={!id && !history ? "page" : undefined}
            onClick={close}
          >
            <Plus />
            New workflow
          </a>
          <a
            href="#/history"
            aria-current={history || id ? "page" : undefined}
            onClick={close}
          >
            <History />
            Run history
          </a>
        </nav>
        <div className="local">
          <Monitor />
          Local workspace
        </div>
      </aside>
      {drawerOpen && (
        <div className="scrim" aria-hidden="true" onClick={close} />
      )}
      <div className="stage" inert={drawerOpen}>
        <header>
          <button
            ref={opener}
            className="icon"
            aria-label="Toggle navigation"
            aria-controls="sidebar"
            aria-expanded={!collapsed}
            onClick={() => toggle(!collapsed)}
          >
            <PanelLeft />
          </button>
          <span className="crumb">
            Workspace <ChevronRight />
          </span>
          {id ? "Run details" : history ? "Run history" : "New workflow"}
          <Connection ready={ready} />
        </header>
        <main key={route}>
          {loaded ? (
            id ? (
              <Details id={id} />
            ) : history ? (
              <Runs page={Math.max(1, Number(route.split("/")[2]) || 1)} />
            ) : (
              <NewRun />
            )
          ) : (
            <p>
              Waiting for the API and database. Use Check again after starting
              the services.
            </p>
          )}
        </main>
      </div>
    </div>
  );
}
