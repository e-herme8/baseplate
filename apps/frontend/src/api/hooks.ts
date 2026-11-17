import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { CurrentUser, ToolManifest } from '@baseplate/shared-interfaces'
import { api, AuthError } from './client'

export function useMe() {
  return useQuery<CurrentUser | null>({
    queryKey: ['me'],
    queryFn: async () => {
      try {
        return await api.get<CurrentUser>('/api/v1/auth/me')
      } catch (error) {
        if (error instanceof AuthError || (error as Error).name === 'AuthError') return null
        throw error
      }
    },
    staleTime: 60_000,
    retry: false,
  })
}

export function useLogin() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (creds: { username: string; password: string }) =>
      api.post<CurrentUser>('/api/v1/auth/login', creds),
    onSuccess: (user) => {
      // Seed ['me'] directly so the shell renders immediately, then drop every
      // permission-derived query. (queryClient.clear() alone does not notify
      // observers of the removed query — the UI would stay on the login screen.)
      queryClient.setQueryData(['me'], user)
      queryClient.invalidateQueries({ queryKey: ['tools'] })
    },
  })
}

export function useLogout() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => api.post<{ ok: boolean }>('/api/v1/auth/logout'),
    onSuccess: () => {
      queryClient.setQueryData(['me'], null)
      queryClient.removeQueries({ queryKey: ['tools'] })
    },
  })
}

/** The registry IS the navigation. No tool is ever hard-coded in the shell. */
export function useRegistry(enabled: boolean) {
  return useQuery<ToolManifest[]>({
    queryKey: ['tools', 'registry'],
    queryFn: () => api.get<ToolManifest[]>('/api/v1/tools/registry'),
    enabled,
    staleTime: 5 * 60_000,
  })
}

export function useTool(toolId: string | undefined) {
  return useQuery<ToolManifest>({
    queryKey: ['tools', 'detail', toolId],
    queryFn: () => api.get<ToolManifest>(`/api/v1/tools/registry/${toolId}`),
    enabled: !!toolId,
    staleTime: 5 * 60_000,
  })
}
