import "@testing-library/jest-dom/vitest";
import { vi } from "vitest";

export class TestEventSource extends EventTarget {
  static readonly instances: TestEventSource[] = [];
  readonly url: string;
  readyState = 1;
  closed = false;
  onopen: ((event: Event) => void) | null = null;
  onerror: ((event: Event) => void) | null = null;
  constructor(url: string) {
    super();
    this.url = url;
    TestEventSource.instances.push(this);
    queueMicrotask(() => this.dispatchEvent(new Event("open")));
  }
  close() { this.readyState = 2; this.closed = true; }
  publish(name: string, data: string) {
    this.dispatchEvent(new MessageEvent(name, { data }));
  }
}

vi.stubGlobal("EventSource", TestEventSource);
vi.stubGlobal("TestEventSource", TestEventSource);
