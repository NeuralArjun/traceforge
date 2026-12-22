import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useApp } from "@/stores/app";
import { api } from "@/services/api";

/** GET a resource; pass null to skip. */
export function useGet<T>(path: string | null, refetchInterval?: number | false) {
  return useQuery({
    queryKey: ["get", path],
    queryFn: () => api<T>(path as string),
    enabled: path !== null,
    refetchInterval,
  });
}

/** GET a resource of the selected project. */
export function useProjectGet<T>(suffix: string, refetchInterval?: number | false) {
  const { projectId } = useApp();
  return useGet<T>(projectId ? `/projects/${projectId}${suffix}` : null, refetchInterval);
}

/** A write that reports errors and refreshes every query afterwards. */
export function useAction<V, T>(run: (value: V) => Promise<T>, done?: (result: T, value: V) => void) {
  const { fail } = useApp();
  const client = useQueryClient();
  return useMutation({
    mutationFn: run,
    onSuccess: (result, value) => {
      void client.invalidateQueries();
      done?.(result, value);
    },
    onError: fail,
  });
}
