// Where the dashboard reads its data from.
// Set this to your repo after you push it (the repo must be public for raw.githubusercontent.com to work):
//   https://raw.githubusercontent.com/<your-github-user>/<repo-name>/main/data/
// Leave it as "./data/" to read the copy deployed next to the page (see README, "private repo" option).
window.PS5_CONFIG = {
  dataBase: "https://raw.githubusercontent.com/YOUR_GITHUB_USER/ps5-tracker/main/data/",
  refreshSeconds: 120,
  staleAfterMinutes: 120
};
