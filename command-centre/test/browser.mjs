// The browser for the e2e tests: Chromium on the machine's GPU. The default headless shell renders WebGL in
// software, where one realistic farm takes ~35 s to build and two on one page freeze it for over a minute;
// on the GPU the same pages are ready in seconds, as in a presenter's Chrome.
import { chromium } from 'playwright';
export const launch = () => chromium.launch({ channel: 'chromium', args: ['--use-angle=metal', '--ignore-gpu-blocklist', '--enable-gpu'] })
  .catch(() => chromium.launch());
