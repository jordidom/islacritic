document.addEventListener("DOMContentLoaded", () => {
  const flashes = document.querySelectorAll(".flash");
  flashes.forEach((flash) => {
    setTimeout(() => {
      flash.style.opacity = "0";
      flash.style.transform = "translateY(-6px)";
      flash.style.transition = "all .35s ease";
      setTimeout(() => flash.remove(), 350);
    }, 3200);
  });

  const track = document.getElementById("carouselTrack");
  const nextBtn = document.getElementById("nextSlide");
  const prevBtn = document.getElementById("prevSlide");

  if (track && nextBtn && prevBtn) {
    const slides = track.children;
    let current = 0;

    function updateCarousel() {
      track.style.transform = `translateX(-${current * 100}%)`;
    }

    function nextSlide() {
      current = (current + 1) % slides.length;
      updateCarousel();
    }

    function prevSlide() {
      current = (current - 1 + slides.length) % slides.length;
      updateCarousel();
    }

    nextBtn.addEventListener("click", nextSlide);
    prevBtn.addEventListener("click", prevSlide);

    setInterval(nextSlide, 5000);
  }
});