import { createAuthClient } from "better-auth/react";

// Browser side: sign in / sign out buttons. Same origin as the app, so no baseURL needed.
export const authClient = createAuthClient();