import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

/**
 * Merges Tailwind CSS classes using `clsx` for conditional logic 
 * and `tailwind-merge` to resolve conflicts between styles.
 *
 * @param inputs - A list of class values (strings, arrays, objects, etc.) to merge.
 * @returns A string of merged, conflict-free Tailwind CSS classes.
 */
export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

/**
 * Utility type to remove the `child` property from a type if it exists.
 *
 * @template T - The type to be processed.
 */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type WithoutChild<T> = T extends { child?: any } ? Omit<T, "child"> : T;

/**
 * Utility type to remove the `children` property from a type if it exists.
 *
 * @template T - The type to be processed.
 */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type WithoutChildren<T> = T extends { children?: any }
  ? Omit<T, "children">
  : T;

/**
 * Utility type to remove both `child` and `children` properties from a type.
 *
 * @template T - The type to be processed.
 */
export type WithoutChildrenOrChild<T> = WithoutChildren<WithoutChild<T>>;

/**
 * Utility type to add an optional HTML element reference to a type.
 *
 * @template T - The base type.
 * @template U - The specific HTMLElement type, defaults to `HTMLElement`.
 */
export type WithElementRef<T, U extends HTMLElement = HTMLElement> = T & {
  ref?: U | null;
};
