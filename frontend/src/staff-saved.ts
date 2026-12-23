import { toast } from "./components/ui/toast";

/** Confirms a staff save in the corner of the screen, wherever the person has scrolled to. */
export const saved = (title: string) => toast.add({ title, type: "success" });
