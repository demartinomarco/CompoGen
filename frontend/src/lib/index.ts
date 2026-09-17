/**
 * Entry point for the `$lib` alias.
 * 
 * This module aggregates shared utilities and types used across the application,
 * allowing them to be imported via `import { ... } from '$lib'`.
 */

import { cn, type WithoutChild, type WithoutChildren, type WithoutChildrenOrChild, type WithElementRef } from './utils';

/**
 * Combines multiple Tailwind CSS class strings into a single optimized string,
 * handling conditional classes and resolving conflicts via `tailwind-merge`.
 *
 * @param inputs - A list of class values that may be strings, arrays, or falsy values.
 * @returns A merged and deduplicated Tailwind CSS class string.
 */
export { cn };

/**
 * A utility type that removes the `child` property from a type if it exists.
 */
export type { WithoutChild };

/**
 * A utility type that removes the `children` property from a type if it exists.
 */
export type { WithoutChildren };

/**
 * A utility type that removes both `child` and `children` properties from a type.
 */
export type { WithoutChildrenOrChild };

/**
 * A utility type that intersects a type with an optional element reference.
 * 
 * @template T - The base type to extend.
 * @template U - The type of the HTML element, defaulting to `HTMLElement`.
 */
export type { WithElementRef };
