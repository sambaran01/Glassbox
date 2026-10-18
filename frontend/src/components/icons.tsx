import type { SVGProps } from "react";
import data from "./icon-paths.json";

type IconProps = Omit<SVGProps<SVGSVGElement>, "name"> & { size?: number; label?: string };
export type IconName = keyof typeof data.paths;

/** Flaticon Uicons Regular Rounded. See /brand/licenses/flaticon.txt. */
export function Icon({ name, size = 20, label, ...props }: IconProps & { name: IconName }) {
  return <svg width={size} height={size} viewBox={`0 0 ${data.units} ${data.units}`} fill="currentColor" role={label ? "img" : undefined} aria-label={label} aria-hidden={label ? undefined : true} focusable="false" {...props}><path transform={`translate(0 ${data.ascender}) scale(1 -1)`} d={data.paths[name]} /></svg>;
}
function named(name: IconName) {
  return function NamedIcon(props: IconProps) { return <Icon name={name} {...props} />; };
}
export const LoaderCircle = named("LoaderCircle"), Menu = named("Menu"), Moon = named("Moon"), PanelLeftClose = named("PanelLeftClose"), PanelLeftOpen = named("PanelLeftOpen"), Sun = named("Sun"), X = named("X"), Database = named("Database"), FlaskConical = named("FlaskConical"), ListTodo = named("ListTodo"), WandSparkles = named("WandSparkles"), Boxes = named("Boxes"), FileText = named("FileText"), Search = named("Search"), Settings2 = named("Settings2"), BookOpen = named("BookOpen"), Box = named("Box"), FolderPlus = named("FolderPlus"), ChevronRight = named("ChevronRight"), ArrowLeft = named("ArrowLeft"), ArrowRight = named("ArrowRight"), Check = named("Check"), CircleAlert = named("CircleAlert"), FileCheck2 = named("FileCheck2"), Fingerprint = named("Fingerprint"), Play = named("Play"), ShieldAlert = named("ShieldAlert"), ArrowUpRight = named("ArrowUpRight"), Award = named("Award"), FileCode2 = named("FileCode2"), FolderKanban = named("FolderKanban"), Package = named("Package"), Save = named("Save");
