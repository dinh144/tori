import { useEffect, type ReactNode } from "react";
import { invalidate, useThree } from "@react-three/fiber";
import { createXRStore, useXR, XR, XRDomOverlay } from "@react-three/xr";
import { Vector2, type Vector3, type WebGLRenderer } from "three";
import { Button } from "./components/ui/button";

// A phone shows the product on the floor and nothing else: no hands or controllers, whose files would come from a CDN.
const store = createXRStore({
  emulate: false, offerSession: false, enterGrantedSession: false,
  hand: false, controller: false, gaze: false, screenInput: false, transientPointer: false,
});

/** Draws the 3D view on the page; undefined when there is none. */
let renderer: WebGLRenderer | undefined;

/**
 * Call it from a click: the browser asks for the camera.
 * The library's own enterAR keeps a session that it could not set up, so the camera would stay on.
 */
export async function enterAr() {
  const gl = renderer;
  if (!gl || !navigator.xr) throw new Error("no 3D view to show in AR");
  const size = gl.getSize(new Vector2());
  const ratio = gl.getPixelRatio();
  const session = await navigator.xr.requestSession("immersive-ar", {
    requiredFeatures: ["local-floor"], optionalFeatures: ["dom-overlay"], domOverlay: { root: store.getState().domOverlayRoot! },
  });
  const present = () => { if (renderer !== gl) throw new Error("the 3D view is gone"); };
  try {
    present();
    await gl.xr.setSession(session);
    present();
  } catch (error) {
    // The visitor may have ended it already.
    await session.end().catch(() => {});
    // three may leave the canvas at the size of AR, and nothing else draws the page again.
    gl.setPixelRatio(ratio);
    gl.setSize(size.x, size.y, false);
    invalidate();
    throw error;
  }
}

/** In AR the product stands on the floor, a step and a half in front of the visitor. */
function Floor({ foot, leave, children }: { foot: Vector3; leave: string; children: ReactNode }) {
  const session = useXR((state) => state.session);
  // Leaving the page or the 3D view also leaves AR.
  useEffect(() => () => { void session?.end().catch(() => {}); }, [session]);
  return <>
    <group position={session ? [-foot.x, -foot.y, -1.5 - foot.z] : [0, 0, 0]}>{children}</group>
    <XRDomOverlay className="ar-leave"><Button onClick={() => void session?.end()}>{leave}</Button></XRDomOverlay>
  </>;
}

export function Ar(floor: { foot: Vector3; leave: string; children: ReactNode }) {
  const gl = useThree((state) => state.gl);
  useEffect(() => {
    renderer = gl;
    return () => { renderer = undefined; };
  }, [gl]);
  return <XR store={store}><Floor {...floor} /></XR>;
}
