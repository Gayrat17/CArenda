import React from "react";

interface RentLineProps {
  renter?: string;
  car?: string;
  plate?: string;
}

/** "Javohir Toshpo'latov, Cobalt 01 A 123 AB": whose contract a window is about. */
export function RentLine({ renter, car, plate }: RentLineProps) {
  return (
    <>
      {renter && <span className="capitalize">{renter}</span>}
      {renter && car && ", "}
      {car} {plate && <span className="num">{plate}</span>}
    </>
  );
}
