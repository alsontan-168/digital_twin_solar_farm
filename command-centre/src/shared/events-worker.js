// Shared worker: one platform event stream per browser origin (see eventHub.js).
import { createHub } from './eventHub.js';
const hub = createHub({ open: (url) => new EventSource(url) });
self.onconnect = (e) => {
  const port = e.ports[0];
  hub.add(port);
  port.onmessage = (m) => hub.receive(port, m.data);
  port.start();
};
