import { useEffect, useState } from 'react';
import { call } from '@/lib/frappe-sdk';

interface UiPermissionFlags {
  write: boolean;
  create: boolean;
}

interface UiPermissionsResponse {
  message?: Record<string, UiPermissionFlags>;
}

// Module-level cache: permission checks rarely change within a session, and
// a failed endpoint should not re-toast on every page mount.
const cache = new Map<string, Record<string, UiPermissionFlags>>();
let failureToastShown = false;

/**
 * Fetch DocType-level write/create permissions for the given DocTypes via
 * `huf.ai.ui_permissions.get_ui_permissions` so pages can hide or disable
 * create/edit controls for read-only users up front instead of failing
 * only on Save. Unknown (loading or errored) doctypes are absent from the
 * map — callers default to permissive to avoid flashing controls away.
 */
export function useDocWritePermissions(doctypes: string[]): Record<string, UiPermissionFlags> {
  const key = doctypes.join('|');
  const [permissions, setPermissions] = useState<Record<string, UiPermissionFlags>>(
    () => cache.get(key) || {},
  );

  useEffect(() => {
    if (!key) return;
    const cached = cache.get(key);
    if (cached) {
      setPermissions(cached);
      return;
    }
    let cancelled = false;
    const names = key.split('|');

    call
      .post('huf.ai.ui_permissions.get_ui_permissions', { doctypes: names })
      .then((response: UiPermissionsResponse) => {
        if (!cancelled && response?.message) {
          cache.set(key, response.message);
          setPermissions(response.message);
        }
      })
      .catch(() => {
        // Non-fatal: leave consumers on their permissive default, but tell
        // the operator once instead of toasting on every page mount.
        if (!failureToastShown) {
          failureToastShown = true;
          console.warn('[ui_permissions] permission check unavailable; create/edit controls left at defaults');
        }
      });

    return () => {
      cancelled = true;
    };
  }, [key]);

  return permissions;
}
