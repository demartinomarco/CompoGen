/** Global login/register dialog state, so any page can ask the user to log in. */
class AuthDialogState {
  open = $state(false);
  mode = $state<"login" | "register">("login");
  reason = $state<string | null>(null);

  show(mode: "login" | "register" = "login", reason: string | null = null) {
    this.mode = mode;
    this.reason = reason;
    this.open = true;
  }
}

export const authDialog = new AuthDialogState();
