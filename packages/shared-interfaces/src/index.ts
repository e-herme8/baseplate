/**
 * The contract, in TypeScript.
 *
 * Backend has the Pydantic version (app/core/manifest.py); this is its mirror.
 * If these two drift, tools silently lose nav entries or permissions — so treat
 * this file as the second half of the contract, not a convenience.
 */

export type HttpMethod = 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'

export interface ToolPermission {
  id: string
  name: string
  description?: string
}

export interface ToolEndpoint {
  id: string
  method: HttpMethod
  path: string
  description?: string
  requiredPermissions?: string[]
}

export interface ToolPageSpec {
  id: string
  route: string
  label: string
  description?: string
  icon?: string
  showInNav?: boolean
  requiredPermissions?: string[]
}

export interface ToolManifest {
  id: string
  name: string
  description: string
  version: string
  icon: string
  author: string
  tags: string[]
  permissions: ToolPermission[]
  api_endpoints: ToolEndpoint[]
  frontend_pages: ToolPageSpec[]
}

export interface CurrentUser {
  id: number
  username: string
  roles: string[]
  permissions: string[]
}
