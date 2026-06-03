import type { Config } from 'tailwindcss'

export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        zara: {
          bg: '#0f1117',
          surface: '#1a1d27',
          border: '#2a2d3e',
          accent: '#6366f1',
          muted: '#64748b',
        },
      },
    },
  },
  plugins: [],
} satisfies Config
