import { Hero } from "@/components/hero/Hero";
import { Footer } from "@/components/sections/Footer";
import { HowItWorks } from "@/components/sections/HowItWorks";
import { Nav } from "@/components/sections/Nav";
import { UseIt } from "@/components/sections/UseIt";
import { WhyOneRequest } from "@/components/sections/WhyOneRequest";

export default function Home() {
  return (
    <>
      <Nav />
      <main>
        <Hero />
        <HowItWorks />
        <WhyOneRequest />
        <UseIt />
      </main>
      <Footer />
    </>
  );
}
