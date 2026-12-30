import type { Preview } from "./bench-data";
import type { HandlebarPreview } from "./bench-mounts";

export interface BenchScene {
  update(): void;
  rotate(): void;
  dispose(): void;
}

export function openScene(host: HTMLElement, options: {
  manual: boolean;
  slug: string;
  signal: AbortSignal;
  startedAt?: number;
  current(): { lamp: boolean; rear_light: boolean; reduced: boolean; preview?: Preview; handlebar?: HandlebarPreview };
  lampUnavailable(light: Preview): void;
  handlebarUnavailable(slug: HandlebarPreview): void;
  lost(): void;
}): Promise<BenchScene | undefined>;
