// Tema guardado, antes del primer pintado. En su archivo y no en index.html porque la política de
// seguridad (netlify.toml) no admite scripts en línea.
try {
  document.documentElement.dataset.tema =
    localStorage.getItem('observatorio.tema') === 'noche' ? 'noche' : 'papel';
} catch (e) {
  document.documentElement.dataset.tema = 'papel';
}
