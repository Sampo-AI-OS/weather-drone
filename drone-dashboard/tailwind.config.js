/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,jsx}'],
  theme: {
    extend: {
      colors: {
        brand: {
          900: '#0a0e1a',
          800: '#0d1321',
          700: '#111827',
          600: '#1a2035',
          500: '#1e2d45',
          400: '#2a3f5f',
        },
        accent: {
          cyan: '#06b6d4',
          green: '#10b981',
          amber: '#f59e0b',
          red: '#ef4444',
          violet: '#8b5cf6',
        },
      },
      fontFamily: {
        mono: ['JetBrains Mono', 'Fira Mono', 'Consolas', 'monospace'],
      },
    },
  },
  plugins: [],
}
