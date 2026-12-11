import { beforeEach, describe, expect, it } from "vitest";
import { NEW, useEditor } from "./editor";
import { addBus, emptyNet, rootOf } from "./netedit";

// The network editor's session: undo and redo are a list of networks, and the two things it can draw
// on (the open project's network, a new one) are each kept while the other is in hand.

const fresh = () => useEditor.setState({ target: "project", key: null, from: "", synthetic: false, net: null, past: [], future: [], pick: null, aside: {} });

describe("the network editor's session", () => {
  beforeEach(fresh);

  it("goes back and forward a change at a time, and forgets what was undone once something else is done", () => {
    const s = () => useEditor.getState();
    const start = emptyNet();
    s().open("ref", "Reference", false, start);
    const one = addBus(start, rootOf(start));
    s().commit(one.net, { kind: "bus", id: one.bus });
    const two = addBus(one.net, one.bus);
    s().commit(two.net, { kind: "bus", id: two.bus });
    expect(s().past).toHaveLength(2);
    expect(s().pick).toEqual({ kind: "bus", id: two.bus });
    s().undo();
    expect(s().net).toBe(one.net);
    expect(s().pick).toBeNull();                              // what was picked may be gone
    s().undo();
    expect(s().net).toBe(start);
    s().undo();                                               // nothing further back
    expect(s().net).toBe(start);
    s().redo();
    expect(s().net).toBe(one.net);
    const other = addBus(one.net, rootOf(one.net));
    s().commit(other.net);
    expect(s().future).toHaveLength(0);
    s().redo();
    expect(s().net).toBe(other.net);
  });

  it("keeps a change of a field without touching what is picked", () => {
    const s = () => useEditor.getState();
    s().open("ref", "Reference", false, emptyNet());
    s().setPick({ kind: "transformer" });
    s().commit(emptyNet());
    expect(s().pick).toEqual({ kind: "transformer" });
  });

  it("puts one drawing aside while the other is in hand, and takes it up again as it was", () => {
    const s = () => useEditor.getState();
    const project = emptyNet();
    s().open("ref", "Reference", true, project);
    const changed = addBus(project, rootOf(project));
    s().commit(changed.net);
    // a new network is asked for: there is none kept, so the screen opens one
    expect(s().resume(NEW)).toBe(false);
    expect(s().net).toBeNull();
    s().open(NEW, "", false, emptyNet());
    expect(s().aside.ref.net).toBe(changed.net);
    s().commit(addBus(s().net!, "1").net);
    // back to the project's: its drawing and its undo list are as they were
    expect(s().resume("ref")).toBe(true);
    expect(s().key).toBe("ref");
    expect(s().net).toBe(changed.net);
    expect(s().past).toEqual([project]);
    expect(s().from).toBe("Reference");
    expect(s().synthetic).toBe(true);
    expect(Object.keys(s().aside)).toEqual([NEW]);
    // and the new one again
    expect(s().resume(NEW)).toBe(true);
    expect(s().net!.buses.rows).toHaveLength(2);
    expect(s().resume(NEW)).toBe(true);                       // already in hand
  });
});
