/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        void: '#050505',
        surface: '#0C0C0C',
        elevated: '#141414',
        hairline: '#242424',
        activeborder: '#525252',
        txtprimary: '#F5F5F5',
        txtsecondary: '#8A8A8A',
        txtmuted: '#4A4A4A',
        sigrec: '#EF4444',
        sigarmed: '#22C55E',
        sigwarn: '#F59E0B',
      },
      fontFamily: {
        sans: ['Inter', 'system-ui', 'sans-serif'],
        mono: ['"JetBrains Mono"', 'ui-monospace', 'SFMono-Regular', 'monospace'],
      },
    },
  },
  plugins: [],
}
