// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { defineConfig, type Plugin } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { createHash } from 'node:crypto'
import fs from 'fs'
import path from 'path'

function normalizeScriptName(value?: string) {
  const raw = String(value || '').trim()
  if (!raw || raw === '/') return ''
  return `/${raw.replace(/^\/+|\/+$/g, '')}`
}

const scriptName = normalizeScriptName(process.env.SCRIPT_NAME)
const publicHostname = process.env.PUBLIC_BASE_URL
  ? new URL(process.env.PUBLIC_BASE_URL).hostname
  : undefined
const apiTarget = process.env.COYOTE4_API_INTERNAL_URL || 'http://api:8001'
const organizationName = process.env.ORGANIZATION_NAME || 'Coyote4'
const localTimeZone = process.env.LOCAL_TIME_ZONE || process.env.TZ || 'UTC'
const stripScriptName = (requestPath: string) =>
  scriptName ? requestPath.replace(new RegExp(`^${scriptName}(?=/)`), '') : requestPath

function readAppVersion() {
  try {
    const versionFile = path.resolve(__dirname, '../release.toml')
    const content = fs.readFileSync(versionFile, 'utf-8')
    const version = content.match(/^application_version\s*=\s*["']([^"']+)["']/m)?.[1]
    if (!version) throw new Error('Missing application_version in release.toml')
    return version
  } catch {
    throw new Error('Cannot read application version from release.toml')
  }
}

function licenseNotices(): Plugin {
  return {
    name: 'coyote-license-notices',
    generateBundle() {
      for (const filename of ['LICENSE.txt', 'COPYRIGHT.txt', 'NOTICE.txt']) {
        this.emitFile({
          type: 'asset',
          fileName: filename,
          source: fs.readFileSync(path.resolve(__dirname, filename), 'utf-8'),
        })
      }
    },
  }
}

// Compare the loaded shell (including Vite's hashed asset URLs) with the
// deployed one, even when two builds share the same application version.
function frontendBuild(): Plugin {
  return {
    name: 'coyote-frontend-build',
    apply: 'build',
    enforce: 'post',
    generateBundle: {
      order: 'post',
      handler(_, bundle) {
        const shell = bundle['index.html']
        if (shell?.type !== 'asset' || typeof shell.source !== 'string') {
          throw new Error('Missing frontend HTML shell')
        }
        const build = createHash('sha256').update(shell.source).digest('hex')
        shell.source = shell.source.replace('</head>', `  <meta name="coyote-build" content="${build}" />\n  </head>`)
        this.emitFile({ type: 'asset', fileName: 'build.json', source: JSON.stringify({ build }) })
      },
    },
  }
}

const environment = String(process.env.ENV_NAME || 'development').trim().toLowerCase()
const environmentSuffix = ({ development: 'dev', testing: 'test', staging: 'stage', production: 'prod' } as Record<string, string>)[environment] || environment
const appVersion = `${readAppVersion()}${environmentSuffix === 'prod' ? '' : `-${environmentSuffix}`}`

// https://vite.dev/config/
export default defineConfig({
  base: scriptName ? `${scriptName}/` : '/',
  plugins: [react(), tailwindcss(), licenseNotices(), frontendBuild()],
  define: {
    __COYOTE4_RUNTIME__: JSON.stringify({
      appVersion,
      environment,
      gensUri: String(process.env.GENS_URI || '').trim().replace(/\/+$/, ''),
      igvUri: String(process.env.IGV_URI || '').trim().replace(/\/+$/, ''),
      igvDataRoot: String(process.env.IGV_DATA_ROOT || '').trim().replace(/\/+$/, ''),
      localTimeZone,
      organizationName,
      scriptName,
    }),
  },
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
    },
  },
  server: {
    strictPort: true,
    watch: {
      usePolling: process.env.CHOKIDAR_USEPOLLING === 'true',
    },
    allowedHosts: [
      ...(publicHostname ? [publicHostname] : []),
      'frontend',
      'localhost',
      '127.0.0.1',
      'host.docker.internal',
    ],
    proxy: {
      ...(scriptName
        ? {
            [`${scriptName}/api`]: {
              target: apiTarget,
              changeOrigin: true,
              rewrite: stripScriptName,
            },
          }
        : {
            '/api': {
              target: apiTarget,
              changeOrigin: true,
            },
          }),
    }
  }
})
