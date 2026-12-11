// See https://svelte.dev/docs/kit/types#app.d.ts
import type { SessionInfo } from "$lib/api/schema";

declare global {
  namespace App {
    interface Locals {
      /** Gateway session token from the httpOnly cookie (never sent to the browser). */
      token: string | null;
      session: SessionInfo;
      /** Theme from the explicit theme cookie; "system" when there is none. */
      theme: "light" | "dark" | "system";
    }
    // interface Error {}
    // interface PageData {}
    // interface PageState {}
    // interface Platform {}
  }
}

export {};
