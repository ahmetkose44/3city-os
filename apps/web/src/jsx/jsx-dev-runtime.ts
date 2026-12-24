import * as D from 'react/jsx-dev-runtime'
import { localize } from './jsx-runtime'

export { Fragment } from 'react/jsx-runtime'
export type { JSX } from 'react/jsx-runtime'

const dev = (D as unknown as { jsxDEV: (...a: unknown[]) => unknown }).jsxDEV
export const jsxDEV = (type: unknown, props: Record<string, unknown>, ...rest: unknown[]) => dev(type, localize(type, props), ...rest)
