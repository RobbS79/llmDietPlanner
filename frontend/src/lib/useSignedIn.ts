// Signed-in state for components that are also prerendered (SSR has no
// localStorage): starts false so the server HTML and the first client render
// match, then reads the session after mount.
import { useEffect, useState } from 'react';
import { hasSession } from './auth';

export function useSignedIn(): boolean {
  const [signedIn, setSignedIn] = useState(false);
  useEffect(() => { setSignedIn(hasSession()); }, []);
  return signedIn;
}
