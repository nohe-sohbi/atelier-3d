import "@testing-library/jest-dom/vitest";
import { afterEach } from "vitest";
import { cleanup } from "@testing-library/react";

afterEach(() => {
  cleanup();
  // Les brouillons gardés dans le navigateur ne passent pas d'un test à l'autre (un test sans navigateur simulé,
  // « @vitest-environment node », n'en a pas).
  if (typeof window !== "undefined") window.localStorage.clear();
});
