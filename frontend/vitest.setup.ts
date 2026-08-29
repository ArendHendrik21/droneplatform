import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";

// vitest doesn't run in "globals" mode here, so @testing-library/react's
// automatic afterEach cleanup (which relies on detecting a global test
// framework hook) never registers - do it explicitly instead, or every
// component test after the first would see the previous test's DOM too.
afterEach(() => {
  cleanup();
});
