import { describe, expect, it } from "vitest";
import { runStanding } from "./run";

const ALL = ["nodal_hc", "orders", "hourly_deployment", "request_baselines", "tornado", "consumption_capacity", "phase_cost"];

describe("where a run stands", () => {
  it("names the stage it is on and how long is left by the last run of its kind", () => {
    const s = runStanding({ state: "running", stages: { all: ALL, done: ["nodal_hc", "orders"] }, elapsed_s: 600, expected_s: 1500 });
    expect(s).toEqual({ done: 2, total: 7, current: "hourly_deployment", leftS: 900 });
  });

  it("gives no estimate before a run of its kind has finished, and never a negative one", () => {
    expect(runStanding({ state: "running", stages: { all: ALL, done: [] }, elapsed_s: 10, expected_s: null }).leftS).toBeNull();
    expect(runStanding({ state: "running", stages: { all: ALL, done: [] }, elapsed_s: 2000, expected_s: 1500 }).leftS).toBe(0);
  });

  it("counts only the stages of this run, and has no current stage once it has ended", () => {
    const s = runStanding({ state: "done", stages: { all: ALL, done: [...ALL, "showcase"] }, elapsed_s: null, expected_s: 1500 });
    expect(s).toEqual({ done: 7, total: 7, current: null, leftS: null });
  });
});
