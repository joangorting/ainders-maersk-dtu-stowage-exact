#!/usr/bin/env python3
"""
Standalone, solver-free, stdlib-only exact rational verifier for Track DK12
(DTU Maritime Lab Container Stowage Master Planning Benchmark, 10.11583/DTU.22293412).

Zero third-party imports. Safe under `python3 -O` (uses explicit `if ... raise`, never `assert`).
All instance parameters, cuts, dual multipliers, Farkas rays, and primal solutions are
parsed and verified in exact arbitrary-precision rational arithmetic (`fractions.Fraction`)
directly in the ORIGINAL 28-container-type formulation (Pacino et al. 2011;
van Twiller, Sivertsen, Pacino, Jensen, EJOR 2024, Section 4.2.1, Eqs. 6-21;
arXiv:2307.07573 Appendix C.1, Eqs. C.1-C.16).
"""

import argparse
import concurrent.futures
import gzip
import hashlib
import json
import math
import os
import sys
import types
from fractions import Fraction


class VerificationError(Exception):
    pass


def _fail(msg):
    raise VerificationError(msg)


def _frac(val):
    if isinstance(val, Fraction):
        return val
    if isinstance(val, int) and not isinstance(val, bool):
        return Fraction(val)
    if isinstance(val, str):
        try:
            return Fraction(val)
        except Exception as e:
            _fail(f'Invalid rational string {val!r}: {e}')
    if isinstance(val, list) and len(val) == 2 and all(isinstance(x, int) and not isinstance(x, bool) for x in val):
        if val[1] == 0:
            _fail('Zero denominator in rational pair')
        return Fraction(val[0], val[1])
    _fail(f'Unsupported rational encoding: {type(val).__name__} ({val!r})')


# Immutable SHA-256 provenance manifest for all 162 official DTU Maritime Lab
# Master Planning instances (DOI 10.11583/DTU.22293412.v1, GPL-3.0+).
OFFICIAL_DTU_SHA256 = types.MappingProxyType({
    'L_10_0_60_1.txt': 'e0ac852319ac97255a2b7d55fe306933c0efc881449acd52e665d802f8823c4d',
    'L_10_0_60_2.txt': 'de7a27a0edfbdbfcd74dbe3406d015fcca235b4ed032b4010e5df0e22d4286b7',
    'L_10_0_70_1.txt': '5fca559cc6ae36c7d2af5ce5987b251dd807edd6a39c6a997225cbda9b78bf98',
    'L_10_0_70_2.txt': '0c3e003007ec473b1cc98aa79b8076db1ed43f647ce906a15ce1cd02775ef5ab',
    'L_10_0_80_1.txt': '3b591ce38aa4452d36bdf11027ea99ed45c923be351fb1145feca3845a4bc473',
    'L_10_0_80_2.txt': 'b9800d2d646599e6340be018551e56dd3e8b60a4519e29f68d29421e59089e6b',
    'L_10_15_60_1.txt': 'ff0449295d20f9116647a125281af2b8009681181db015ea197fd5c2025d310e',
    'L_10_15_60_2.txt': '6ad72250ea1ddc2f4f647031df7bb8202645f5c7bd659f726830a70845c891d4',
    'L_10_15_70_1.txt': 'e3c52c667a04b48abfb1056a842b449f25e31f1e0c7a8bee08d87ff8b85ebf92',
    'L_10_15_70_2.txt': '7bff89658edf0d3a8f7eaf41d9492a75da0391ecd07103422a01d810c4692100',
    'L_10_15_80_1.txt': '40cd72a04c6773bf32e8c5d7785f2caeffaad42c21a9e95e8a1bda35bd2144cd',
    'L_10_15_80_2.txt': '70d1281bf229c5ce223b43c77004b743de3f50a2f11a684b4929038c6a201aa9',
    'L_10_30_60_1.txt': '72d93c8d1cba362cce0f4537e48126862563b98e2b6903d4ec79ed51096a815d',
    'L_10_30_60_2.txt': '838d25af561268e6b79491516ee36b89d23ac14f91800575b2f3b23decc58560',
    'L_10_30_70_1.txt': '98aa8c4625740df1e747b1b50e54ac617dd1cce35301c84e508b649d8d90fba1',
    'L_10_30_70_2.txt': 'f25608848b2f5c2df557587014009cec006ea8e541c8a2c967f2e3795368cce2',
    'L_10_30_80_1.txt': '997cbc78c79e815ff94dac8bbc9843fbcbad729163167c0b23cf4e4206bd35f4',
    'L_10_30_80_2.txt': '2f5120cca9488c3034fefe4d102685a678e26b189d72572cc6bbde90b8f7ea8f',
    'L_5_0_60_1.txt': 'bb1f9e09eac32f055789d9308531700559978925a2a733b46c85f8d64d839b7e',
    'L_5_0_60_2.txt': 'e88ea1cad1e9ccb9bed8073a13e9fc22bb92b70d51682f5a19fcb36256bdc461',
    'L_5_0_70_1.txt': 'fd3d80a6b836635de5801584eb2cdccea5e26ce08185065044322b6afd8774a8',
    'L_5_0_70_2.txt': '1694d7d8cacc7ebb33e164bf8e09b9c238b6a68fe91bef8d4865b3170e638f69',
    'L_5_0_80_1.txt': 'fb82a7f5ca29512eb2aa3552218f629d4e92e041430902bb89464b32e3003c30',
    'L_5_0_80_2.txt': '3682106c566f0332346d861f7b8b4970222fdd22b75012e8353c5ff67746d75e',
    'L_5_15_60_1.txt': 'a4c02865a2d0f9879c4ebe8d39b7809b159b5484abc4ee03eb532fd9b1d7a125',
    'L_5_15_60_2.txt': 'b983133d28ac7217876055dcda2a884a460ab848961d2781454bc3ad73f9e379',
    'L_5_15_70_1.txt': '3bac2a53e094bd07c4490c063881c0c588497e10775d95b95095d221d3d50cb0',
    'L_5_15_70_2.txt': '873785778786b4bf28c52d29045abff85ecc49383d8288d099f4008c20d01da7',
    'L_5_15_80_1.txt': 'c443adfd66b35298af9e5aeb42830cb21790826675737941d2c495473e901597',
    'L_5_15_80_2.txt': 'e971f0b419ecc595d26d0280af1c346616e3b4014a543ecd171a665502d8bdd5',
    'L_5_30_60_1.txt': '0a5a2e2d5b2c460466e888c50651aecb8f8bddf900ae66d2be75a546e762fe85',
    'L_5_30_60_2.txt': '4d05f77674f7274b16db5727267d9a5997b754c2a517f81a7915cc341a798105',
    'L_5_30_70_1.txt': '8eed8fa2e0d6bcfa8df9e1c345972a291b06c012733d2ecc43bf951578c9dfd0',
    'L_5_30_70_2.txt': '38a77948eff92fa1d496bec380ec09d70a6a1abd738b830f278d0178dd315ef7',
    'L_5_30_80_1.txt': 'adbf77bd6a9939f4b7487dc7aa7b5f5493f0d6144c041244cc64188d076219ca',
    'L_5_30_80_2.txt': '0ca1bab943cd0dc6a4dd2a7a265a576eeedae3490263f5b7259b21f50801b228',
    'L_7_0_60_1.txt': 'f04f6bd13e4841e1191a1f0a4d7854303a31fc1dd5c2e078b14f5ace756a1ff0',
    'L_7_0_60_2.txt': 'd51a5c0f7d8909f2d2da895a705f994bf71696ab432591fc8fd516c31f8d0581',
    'L_7_0_70_1.txt': '0ec92477736227818774c98e5af46a85a042380b99ff5eb743bcc8b5fc0b359e',
    'L_7_0_70_2.txt': '6d69d25660da1dbb24e763dd9860f6e3772e4c9d1c6df5f4cfb70eb159fbdd42',
    'L_7_0_80_1.txt': '5b25b8264a7e14f473622ba7b83deb26f124bf7e5635557595a3d5b384f170df',
    'L_7_0_80_2.txt': '79fb8712eb7b355b9c55b1d704d1950300406be2298874df2abfc3a70f6dbfef',
    'L_7_15_60_1.txt': 'de547f64a6e83804cc0ce7db21a3bf44c18fd37cb96df7d38b49a4cd4234ba20',
    'L_7_15_60_2.txt': '2378de12874f762794c5d3eba208f60c38d335b325c70d06536b3a3be07a6df0',
    'L_7_15_70_1.txt': '5df113536c193fcf2487e3c9f4d43bb69bd7697a18ededa4ab22d9d49a24eee6',
    'L_7_15_70_2.txt': '21f717a5be8ed12642ffdba68a5fb4ef804257406a0c3528d6bc4d9e6f53b699',
    'L_7_15_80_1.txt': '111de1f40dbc4588e06ec044f0d114f461a047715ef7e11cb5ca1f5e535efbf7',
    'L_7_15_80_2.txt': '3d68ccca3e1ebb5c57708fccf9bd323ffd94c77aa9243d7f71cf6e860e9420e0',
    'L_7_30_60_1.txt': 'd7916d607b7b3c1d5255f42db093e7f94a63f048019d135908dd259c50c59fb6',
    'L_7_30_60_2.txt': 'de5beec63ce8d746ba17f255bcc1b082248ad367b7f8f06f5fcc936f575cbe06',
    'L_7_30_70_1.txt': '7cc92cd9ac6afe078b45b827041633c57b1dfbd5c25c632a4ac4a340f71a704a',
    'L_7_30_70_2.txt': 'ab530b90a3e9714fcde577abd3b06513012e01724247947f5ff4db0270c8fd1a',
    'L_7_30_80_1.txt': '6992562cbaa2decba208549c3d02c28882d35f5c732d1035faa72b09a84a035f',
    'L_7_30_80_2.txt': '78561888a62b4beebfc0033e41c793a9ffca8785813dcecf30c980f80e7188bd',
    'M_10_0_60_1.txt': 'a84af4e77b4336e2a76daafb614b79ac1b8e58ad40178c424084a1243387c67e',
    'M_10_0_60_2.txt': '4756a3cf3c2478556cf133dd3b6c65c330ce9a90e4da4bf62af25a160e15853b',
    'M_10_0_70_1.txt': '98a728dbfe625f9ec7f358256cb6c97f23af3b4978a3efc1500f894291a2288b',
    'M_10_0_70_2.txt': '710546274ef4f14c1f9b26e0171bed9cc1774fe6e7fe3a2edc505a0610571691',
    'M_10_0_80_1.txt': 'd6f0cf1ac2101a2cd964b226d23a81f0686ff67bd23e7d7247bad28730ad3ac0',
    'M_10_0_80_2.txt': 'f5240db854d20c712fdc27e44006d62cb81af132b66aa11012041b19ade9a086',
    'M_10_15_60_1.txt': 'cbfc113050003be241797dc4a5993b4208613af21c6b0f40fc73714feceaae07',
    'M_10_15_60_2.txt': '0f1641ca99060761e895f9a8c9f5bb8a24256ca9945c451f916e5d2163d6abb3',
    'M_10_15_70_1.txt': 'f95f0e026e4e63e167d6d57de0099c2d065a644396c67250bba2fdd2ef8878d2',
    'M_10_15_70_2.txt': '01315c62a3e0beccd3b0565384f2863b368217771a765021c1603cd761822f5a',
    'M_10_15_80_1.txt': '77d8656785d1dea4908bae99935fe3110e1742606f35091b3ed4fc071cd01190',
    'M_10_15_80_2.txt': 'e41d45e0e79b45ef638a22b8f104481b58c57ac51f2deb53a572aa5979cd86e2',
    'M_10_30_60_1.txt': '3d9a99e91a8d2ec780f686e73c968c4c1233dee16b0680284a73af1287c97ef1',
    'M_10_30_60_2.txt': '9f04058128c3399b2fc77db065a80a0967df30052dbb2a65965f875798b93d00',
    'M_10_30_70_1.txt': '57d1c6f89b9569296936a7f9ad47e019825f1c62c07f36843b63fef213a53fc9',
    'M_10_30_70_2.txt': 'ae0e600e661d478f91885d51dbb32c4002697c789238bf88c0907818615b8953',
    'M_10_30_80_1.txt': '3206bcf9937faae0d6a84a9d3096cc2970dc7c52a346137826120b2bd77ddda9',
    'M_10_30_80_2.txt': '46d0fd4dc3757978a00a4b370fbba875e6044347a5c050b3bbddbff02164b1dd',
    'M_5_0_60_1.txt': '40f5b3512d343cf4e1bf3f6fce5dc9a9ffe803845c92553e68bd46e564d62743',
    'M_5_0_60_2.txt': '7d61fac2eba00302a54f4cc96467f1ee32e6276534a4237da44f6eae9c75246f',
    'M_5_0_70_1.txt': '12044d7c7b623f0a6bf339a068d8e4311243024c0bb4e2f27ce6b49f15284670',
    'M_5_0_70_2.txt': '539107138dcaea21fdd28d58b3ee5b79cf471ba5660ace7fb26200054c33ffc9',
    'M_5_0_80_1.txt': '907f0b46a2d906d5bb7714c2597628ab2edae700107f1de78de53f87fa05b7e8',
    'M_5_0_80_2.txt': '1cbf814c454b49cfb69af0d6a7bd716c02c663add131df22d6d35383fd3d30b5',
    'M_5_15_60_1.txt': '2a3591fde8b160cc2f15a8bb0ce24dd999c0b560d460621a4ae4354d39cf4014',
    'M_5_15_60_2.txt': '1529a899e456f8e0bbb3bac5eba4f923a2be0edbb0f409ef7457d923805398b1',
    'M_5_15_70_1.txt': 'e230d8a9dba62d532d4ab0f135dc98ff5c3d761926702b7ac6cbb7a318ff3923',
    'M_5_15_70_2.txt': 'c5ad832b915e983149500c4f568b25399ad9f6b5d81551b4ddc4bc033111a545',
    'M_5_15_80_1.txt': 'ec17c5418f72055b3dc1382d75bdc9a3038c741a8faa39d32f0e413d8bbd43c6',
    'M_5_15_80_2.txt': 'c589b2b4ebbd44320ec3419595e0c740d133ed567044c0c38d94c3ad670479f2',
    'M_5_30_60_1.txt': '9dd4983a4982ad75573c349887d768b05414997605e6c6a4690174a8289b49b1',
    'M_5_30_60_2.txt': '27af94e160a81fd79efff15dcbe0699b0cc4534b18e862d169205c5a0fee00b7',
    'M_5_30_70_1.txt': 'cf8938f3f6941ad702727decfbfcabc90c9c69e4a42d2590133a9b79a7452764',
    'M_5_30_70_2.txt': '0663f5d4f69fac322c6890edef3ca1c354dfde9f39fd594d05533d0d75e548f9',
    'M_5_30_80_1.txt': 'c699d5d7a00ee7205938d885c637ca093c6ee81660375c21cf3ac9daf1a7d892',
    'M_5_30_80_2.txt': '9012a65e27acaabed8e0c1f5e66f407d8ab3732bc136d269246efa88d439fd94',
    'M_7_0_60_1.txt': '60605272e1cf83de4853419f4d173e9855ad949acad1febdcd821a076b9396ff',
    'M_7_0_60_2.txt': 'b8e80dd3c2bc9f9aa728b69fa2e6dbd344a787777d78eca0376d0472753eb1e0',
    'M_7_0_70_1.txt': 'abca4955d35713ec8f54c3bfa30256d4d3d32415055c79d52b0f8f73680d65ce',
    'M_7_0_70_2.txt': '63bcaa114b96ca52a706aa471f24aa18d7816ae7819b6daa8573fa7dbbc2e5d2',
    'M_7_0_80_1.txt': '93ec0129e97128e0fd75124e06c31493ec37c4f5c6c08a69e30d27390f519595',
    'M_7_0_80_2.txt': '5c32440afaf0a3cec72ee64acbe8e472c7c30c02c7872be015d5d1f8862c984a',
    'M_7_15_60_1.txt': '7750fad4b6423ce0fb509eee48fffe97ccbb79c1fd3f0bab0a6806e31be57e6c',
    'M_7_15_60_2.txt': '24794725de1dbd6db4b52c747c7f653be814665d95a2b7b021ecbf33674a6324',
    'M_7_15_70_1.txt': '02107e85d38c5654e350c91a65d8dbc35a79a289797605d8ba03fa8a946e0b58',
    'M_7_15_70_2.txt': '0a9bdf77ebdb7d7c359ce3b8a1c9b280cea18a37a1122147b964957d273df057',
    'M_7_15_80_1.txt': '67ed103f96948a1a6e6f82b5f1184771d06ea9aa983ece0ba2e6cadbd78c5bfc',
    'M_7_15_80_2.txt': '5a5bdc658745884d19c866af71d65f9b5336b93bfd3d3ad60ede4cfe60229ef7',
    'M_7_30_60_1.txt': '37c49a24a7741425933b8034372c34526457d31095a35217f589e20afa815ce3',
    'M_7_30_60_2.txt': 'e11aa6d2b2208526a01886cf5605a9d75454a65b3b31dfc81da802216652311e',
    'M_7_30_70_1.txt': '3ff11701fc7117ce826c8272e45a19022d19790cd0966ab5b4e4add8d287a271',
    'M_7_30_70_2.txt': '64207cc9b19b7ef6d086dd87ec34ccb89fd79ca675a366fffa6c894af0ebe236',
    'M_7_30_80_1.txt': 'c6ca71ce8b173814b0035e9b22e659d14096604c6a19aca2523effa4bfce9a47',
    'M_7_30_80_2.txt': '216959c042f241b8ff64d58d443bf489a960fb29fac01d40b4ccf2a65d75cee2',
    'S_10_0_60_1.txt': 'f6192e8498624a39516ea5eef41487671a947202c0ff05eaef93bd55530825a2',
    'S_10_0_60_2.txt': 'e267246dc5a55af426672cf39f981bc7e1eaa05a6f363a0486b5813f7d61f532',
    'S_10_0_70_1.txt': 'a215db328b5e43dc1b88c16609611be7b3d31d73d403e145e4e2eda3f1101463',
    'S_10_0_70_2.txt': 'e3ce902e87f7cf5de0f677b74c94579d0d42fe35f63ead32bbfe9e89b354b311',
    'S_10_0_80_1.txt': '00a29c1d3a40160a97774c87c6d451599f8aa7afdac994ed0bb9d8ead39e9c53',
    'S_10_0_80_2.txt': '9a9ed3210463145bb564588fd7247141a24f8ade78e3ec306110ef91befa5e4f',
    'S_10_15_60_1.txt': '105d2fb423427d77e876d0c7d51f41f4b7ce3de2df96869ec0f90b4bc34ebfce',
    'S_10_15_60_2.txt': '69bf7a1ef911b0bd72190dbb1b1618927843b7f475f966011d35c0e715065026',
    'S_10_15_70_1.txt': '9c817628244825b0481cb3152e2cc5a32e76ec81f30f470ae7b24460f28d76d6',
    'S_10_15_70_2.txt': '480c6527e7ca2188afee534ae8a76915565f5607c60e956442c81b9d579e224a',
    'S_10_15_80_1.txt': '694794a320591395f091d1b3c261e0c73ed2ad8892f6a799db8cf21fd6de10e9',
    'S_10_15_80_2.txt': 'd731610b884616439dc9c7e5fed807911f8ebd8ef7e939ed7a6e56dbe4f32538',
    'S_10_30_60_1.txt': 'aeea55b595c32579e78a99057f1ee1045b8e6e0f680c74fe68ca934652b75e18',
    'S_10_30_60_2.txt': 'cadb29099cf5168555c5247e499151ba3560e87743ce8b6709d068f2d3e05ad1',
    'S_10_30_70_1.txt': '0e48a78f51ad656f6c8ef3ea666d7fa678df874d6c3429d81cafa414a37e2abe',
    'S_10_30_70_2.txt': 'f750d75ef39bf533469c560bf5296d7281a3a5f7bdd5d60101ca934292e691a2',
    'S_10_30_80_1.txt': 'b13bf2670e68a7bd442e7b9f90aae4a06de5d7c6411eb73ee4735a95b1e450b1',
    'S_10_30_80_2.txt': 'b86c5ebd0a9e0a1ab3ffb4e7402fc7ca77864aaf31e4a71131c9e51c0466f7f7',
    'S_5_0_60_1.txt': 'f9913291e635cd113471556bccb12a656655e45312eec15aa5a6c6eb16896439',
    'S_5_0_60_2.txt': '24e06d306fc98a1a1390a354d8cf22343686e0fa4c9dc2f6eed6df3b33966f39',
    'S_5_0_70_1.txt': 'bc142ab9712bf8dc10ceb2616ae9067672996aa55c0f0b2a0f2e26f829a88a2f',
    'S_5_0_70_2.txt': '4224938eab5d58d0ef5a8598a3247deab4ca5be2fef97da57f239ccb16448291',
    'S_5_0_80_1.txt': 'c938833837b4632224f1d2c298b143d8fcbc4382a1950d8e6b61b6c855efa836',
    'S_5_0_80_2.txt': 'ef0031f75262640143e6b41d0b2ca9905bf1cd5db6df2be2ced0b7cd05f01639',
    'S_5_15_60_1.txt': '484396474387044deb39d9173d3e8149b823c8891ffcbbccde8d497cd0b7a703',
    'S_5_15_60_2.txt': 'd4929466ec4d2a8abab0855f5038398e596d66954837970562264b1116d548f0',
    'S_5_15_70_1.txt': '381f4a85d1935ea5ba028bef0bd9da359e9831d739dd25e6ec452a67593c861e',
    'S_5_15_70_2.txt': 'b719a6ee291edcba0e9ccf1e0ae000cf1eb923009f15a0b914557e9061916478',
    'S_5_15_80_1.txt': '4f6b53d3a262f22ad86c69790d9558dc1746c4e17b0f0bbec10719c210c0354f',
    'S_5_15_80_2.txt': 'f1daa4a98c604acd76fed36db061b8544f011c85d7ee09d81008f509a4b4e567',
    'S_5_30_60_1.txt': 'd83b32de158df4a694a058ab5b6115bc55ab5c80f7b6d59066b0c6151a581881',
    'S_5_30_60_2.txt': '73cd416cc8bffbd264e0859a23827e25348525260bc438ba779224e48af996b6',
    'S_5_30_70_1.txt': 'ced09aaefbcc871bca74a3cb47e1a3f340510398a22de182b809107971f046ca',
    'S_5_30_70_2.txt': '897095f4bdccadd9d960d9363025c85bbddf3976c54410c691b5bd51adc25232',
    'S_5_30_80_1.txt': '51e5d7e6c0b7b8279f57df50ab86c3b1f798864e55f6d56e6feb8cd675b7e308',
    'S_5_30_80_2.txt': '8f600c7ada20dcb7d3e1be1e4eb1dd7be8936c3767e037dc7afb802f81bf8d6a',
    'S_7_0_60_1.txt': '31ab430d8ff4e224ffdad57effb4b97e25b9caa09521b0b4ee8bf0245e7ad724',
    'S_7_0_60_2.txt': '5295af431160cf86a792a705926936c89ea2b84947aa0313225e822dba781550',
    'S_7_0_70_1.txt': '0a82d988232dabcd8f78993ae12152aa68f3f0e0cd38d802bc5403e4397e82a7',
    'S_7_0_70_2.txt': 'ca66a570e3878bea4bbfbb7788e9606574a2684317cca97507540c3ee11e89ac',
    'S_7_0_80_1.txt': '0f813c975d3703ca4b1858400da4b506c92f5e233cc2487c9121000805400e44',
    'S_7_0_80_2.txt': '20df22d06f333d4124d26dcfbd13644728229f883dd6c208af8860efceb966f1',
    'S_7_15_60_1.txt': '7f908ef6a67f86139fb4a2db3414f53bca19d7d2b79e1cda10f6ecd139a71244',
    'S_7_15_60_2.txt': 'b30d95ef2ef1f66a5d7f32a5a1659e280b3b21d36693ac688d5f015bbd6b80bf',
    'S_7_15_70_1.txt': '14199b723ec4aaf24b6652f54e5f0b16c2d16c681e4eb4de2a6ef95fa34769b4',
    'S_7_15_70_2.txt': 'd2a67d14865558a0ca3a25e40dba4da1dc0e1557da58612eb63b5911a944c87d',
    'S_7_15_80_1.txt': 'bdc4153a981a0dd6d6b026d18930bee38d47d6fe47f2752654fcba3d4983da9f',
    'S_7_15_80_2.txt': '08cf5e3eaa5c79c20c2da16d44bc27765b2bbd11f5b3610cb063975dca6028fc',
    'S_7_30_60_1.txt': '0d896ae80fc314621fddf3833e5c94d8c0203604b2204fff150e2c4171585cc3',
    'S_7_30_60_2.txt': '7fae339e819db1f6e25038461d0a71c1c039115e359cdaebb9dd8fd218136345',
    'S_7_30_70_1.txt': 'b083bd8ffb23bd3330c5f12eb2f44188b5b2ab644d614b99731a48f4c32efb95',
    'S_7_30_70_2.txt': '78e63d9c5e6ab8e0a0b4090a98c64c34db353c964bba89139c26567c20da42aa',
    'S_7_30_80_1.txt': '67a8ad32db1d629aad0722a1dd35aaa29fc467e923783891e4e9e37a72da6840',
    'S_7_30_80_2.txt': '3f523449f3bc6e0c617a546c00a799202b97844ec58b4eca262004b93b23e3b9',
})


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def parse_dtu_instance_bytes(raw_bytes):
    """Parse raw DTU 10.11583/DTU.22293412 instance bytes in exact Fraction arithmetic."""
    lines = raw_bytes.decode('utf-8').splitlines()
    it = iter(lines)
    n_ports, n_bays, n_locs, n_bins, n_types = map(int, next(it).split())
    locs_over = list(map(int, next(it).split()))
    locs_under = list(map(int, next(it).split()))
    locs_over_in_bay = [list(map(int, next(it).split()))[1:] for _ in range(n_bays)]
    loc_bay = list(map(int, next(it).split()))
    cap_teu = list(map(int, next(it).split()))
    cap_feu = list(map(int, next(it).split()))
    cap_reefer = list(map(int, next(it).split()))
    cap_weight = [Fraction(s) for s in next(it).split()]
    loc_lcg = [Fraction(s) for s in next(it).split()]
    loc_vcg = [Fraction(s) for s in next(it).split()]
    loc_tcg = [Fraction(s) for s in next(it).split()]
    bay_buoy = [[Fraction(s) for s in next(it).split()] for _ in range(n_ports - 1)]
    bay_bins = [list(map(int, next(it).split())) for _ in range(n_bins)]
    bay_lw = [Fraction(s) for s in next(it).split()]
    bay_lcg = [Fraction(s) for s in next(it).split()]
    bay_vcg = [Fraction(s) for s in next(it).split()]
    bay_tcg = [Fraction(s) for s in next(it).split()]
    bay_min_shear = [Fraction(s) for s in next(it).split()]
    bay_max_shear = [Fraction(s) for s in next(it).split()]
    bay_max_bend = [Fraction(s) for s in next(it).split()]
    disp = [Fraction(s) for s in next(it).split()]
    min_lcg = [Fraction(s) for s in next(it).split()]
    max_lcg = [Fraction(s) for s in next(it).split()]
    max_vcg = [Fraction(s) for s in next(it).split()]
    min_tcg = [Fraction(s) for s in next(it).split()]
    max_tcg = [Fraction(s) for s in next(it).split()]
    ctypes = []
    for _ in range(n_types):
        L_tok, W_tok, C_tok = next(it).split()
        ctypes.append((int(L_tok), Fraction(W_tok), C_tok))
    demands = {}
    for o in range(1, n_ports + 1):
        for dest in range(o + 1, n_ports + 1):
            vals = list(map(int, next(it).split()))
            demands[(vals[0], vals[1])] = vals[2:]
    rob = {}
    for p in range(2, n_ports + 1):
        for l in range(1, n_locs + 1):
            vals = list(map(int, next(it).split()))
            rob[(vals[0], vals[1])] = vals[2:]
    return {
        'n_ports': n_ports, 'n_bays': n_bays, 'n_locs': n_locs, 'n_bins': n_bins, 'n_types': n_types,
        'locs_over': locs_over, 'locs_under': locs_under, 'locs_over_in_bay': locs_over_in_bay,
        'loc_bay': loc_bay, 'cap_teu': cap_teu, 'cap_feu': cap_feu, 'cap_reefer': cap_reefer,
        'cap_weight': cap_weight, 'loc_lcg': loc_lcg, 'loc_vcg': loc_vcg, 'loc_tcg': loc_tcg,
        'bay_buoy': bay_buoy, 'bay_bins': bay_bins, 'bay_lw': bay_lw, 'bay_lcg': bay_lcg,
        'bay_vcg': bay_vcg, 'bay_tcg': bay_tcg, 'bay_min_shear': bay_min_shear,
        'bay_max_shear': bay_max_shear, 'bay_max_bend': bay_max_bend, 'disp': disp,
        'min_lcg': min_lcg, 'max_lcg': max_lcg, 'max_vcg': max_vcg, 'min_tcg': min_tcg,
        'max_tcg': max_tcg, 'ctypes': ctypes, 'demands': demands, 'rob': rob,
    }


def parse_dtu_instance_exact(path):
    """Parse raw DTU 10.11583/DTU.22293412 instance file in exact Fraction arithmetic."""
    with open(path, 'rb') as f:
        raw_bytes = f.read()
    return parse_dtu_instance_bytes(raw_bytes)


def build_canonical_28type_lp(d, cT=Fraction(1), cO=Fraction(100), branch_fixings=None, rob_convention='port1_ov'):
    """
    Independently regenerate the EXACT ORIGINAL 28-type LP matrix + proven valid inequalities
    (Theorems 2, 3, 4) directly from raw DTU instance data `d`.
    Uses exact rational (unfloored) column upper bounds so every dual bound is valid for
    BOTH continuous x >= 0 and integer x in Z_+.
    Zero solver-supplied matrix entries are ever trusted.
    """
    if rob_convention not in ('port1_ov', 'literal_c3'):
        _fail(f'Unknown rob_convention: {rob_convention!r}')
    p1_rob_ov = (rob_convention == 'port1_ov')
    P = d['n_ports']
    L = d['n_locs']
    B = d['n_bays']
    T = d['n_types']
    TR = [(o, dest) for o in range(1, P + 1) for dest in range(o + 1, P + 1)]
    teu_f = [Fraction(1) if ct[0] == 20 else Fraction(2) for ct in d['ctypes']]
    is40 = [ct[0] == 40 for ct in d['ctypes']]
    isR = [ct[2] in ('RC', 'HR') for ct in d['ctypes']]
    wt_f = [ct[1] for ct in d['ctypes']]
    over_with_under = [l for l in d['locs_over'] if d['locs_under'][l - 1] > 0]
    over_set = set(over_with_under)
    bay_locs = {b: [] for b in range(1, B + 1)}
    for l in range(1, L + 1):
        bay_locs[d['loc_bay'][l - 1]].append(l)

    if branch_fixings is None:
        branch_fixings = {}
    else:
        for (p, l), val in branch_fixings.items():
            if not (1 <= p <= P and l in over_set and val in (0, 1)):
                _fail(f'Invalid branch fixing ({p}, {l}) = {val}')

    rob_on_cache = {}
    for p in range(1, P):
        for l in range(1, L + 1):
            arr = [0] * T
            for dest in range(p + 1, P + 1):
                r_arr = d['rob'][(dest, l)]
                for tau in range(T):
                    arr[tau] += r_arr[tau]
            rob_on_cache[(p, l)] = arr

    def rob_on(p, l):
        return rob_on_cache[(p, l)]

    def rob_dis(p, l):
        return [0] * T if p == 1 else d['rob'][(p, l)]

    cols_lb, cols_ub, cols_c = [], [], []

    def add_var(lb, ub, c=Fraction(0)):
        idx = len(cols_lb)
        cols_lb.append(lb)
        cols_ub.append(ub)
        cols_c.append(c)
        return idx

    x_idx = {}
    for t in TR:
        dem = d['demands'][t]
        for tau in range(T):
            if dem[tau] > 0:
                for l in range(1, L + 1):
                    if isR[tau] and d['cap_reefer'][l - 1] == 0:
                        continue
                    if is40[tau] and d['cap_feu'][l - 1] == 0:
                        continue
                    if d['cap_teu'][l - 1] == 0:
                        continue
                    # Exact rational (unfloored) upper bounds: valid for BOTH continuous x >= 0 and integer x in Z_+
                    ub_x = min(
                        Fraction(dem[tau]),
                        Fraction(d['cap_teu'][l - 1]) / teu_f[tau],
                        d['cap_weight'][l - 1] / wt_f[tau],
                    )
                    if is40[tau]:
                        ub_x = min(ub_x, Fraction(d['cap_feu'][l - 1]))
                    if isR[tau]:
                        ub_x = min(ub_x, Fraction(d['cap_reefer'][l - 1]))
                    x_idx[(t, tau, l)] = add_var(Fraction(0), ub_x)

    W_idx = {(p, l): add_var(Fraction(0), d['cap_weight'][l - 1]) for p in range(1, P) for l in range(1, L + 1)}
    S_idx = {(p, b): add_var(d['bay_min_shear'][b - 1], d['bay_max_shear'][b - 1]) for p in range(1, P) for b in range(1, B + 1)}
    A_idx = {(p, b): add_var(Fraction(0), None) for p in range(1, P + 1) for b in range(1, B + 1)}
    yT_idx = {p: add_var(Fraction(0), None, cT) for p in range(1, P + 1)}
    delta_idx, yO_idx = {}, {}
    for p in range(1, P + 1):
        for l in over_with_under:
            lu = d['locs_under'][l - 1]
            rob_a_u = sum(rob_dis(p, lu))
            lb_d = Fraction(1) if rob_a_u > 0 else Fraction(0)
            ub_d = Fraction(1)
            if (p, l) in branch_fixings:
                v_fix = Fraction(branch_fixings[(p, l)])
                lb_d = v_fix
                ub_d = v_fix
            delta_idx[(p, l)] = add_var(lb_d, ub_d)
            yO_idx[(p, l)] = add_var(Fraction(0), None, cO)

    rows = []
    row_tags = []

    def add_row(tag, lb, ub, ents):
        rows.append((lb, ub, ents))
        row_tags.append(tag)

    # 1. Demand equalities (C.2)
    for t in TR:
        dem = d['demands'][t]
        for tau in range(T):
            if dem[tau] > 0:
                ents = [(x_idx[(t, tau, l)], Fraction(1)) for l in range(1, L + 1) if (t, tau, l) in x_idx]
                add_row(f'dem:{t[0]}:{t[1]}:{tau}', Fraction(dem[tau]), Fraction(dem[tau]), ents)

    # 2. Block capacities (C.4)-(C.6) and block weight W[p, l]
    for p in range(1, P):
        tr_on = [t for t in TR if t[0] <= p < t[1]]
        for l in range(1, L + 1):
            rn = rob_on(p, l)
            ents_teu = [(x_idx[(t, tau, l)], teu_f[tau]) for t in tr_on for tau in range(T) if (t, tau, l) in x_idx]
            rem_teu = Fraction(d['cap_teu'][l - 1]) - sum(rn[tau] * teu_f[tau] for tau in range(T))
            if ents_teu:
                add_row(f'cap_teu:{p}:{l}', None, rem_teu, ents_teu)
            ents_f = [(x_idx[(t, tau, l)], Fraction(1)) for t in tr_on for tau in range(T) if is40[tau] and (t, tau, l) in x_idx]
            rem_f = Fraction(d['cap_feu'][l - 1] - sum(rn[tau] for tau in range(T) if is40[tau]))
            if ents_f:
                add_row(f'cap_feu:{p}:{l}', None, rem_f, ents_f)
            ents_r = [(x_idx[(t, tau, l)], Fraction(1)) for t in tr_on for tau in range(T) if isR[tau] and (t, tau, l) in x_idx]
            rem_r = Fraction(d['cap_reefer'][l - 1] - sum(rn[tau] for tau in range(T) if isR[tau]))
            if ents_r:
                add_row(f'cap_r:{p}:{l}', None, rem_r, ents_r)
            used_w = sum(rn[tau] * wt_f[tau] for tau in range(T))
            ents_w = [(x_idx[(t, tau, l)], -wt_f[tau]) for t in tr_on for tau in range(T) if (t, tau, l) in x_idx] + [(W_idx[(p, l)], Fraction(1))]
            add_row(f'W_def:{p}:{l}', used_w, used_w, ents_w)

    # 3. Hydrostatic stability (C.7)-(C.11)
    lw_lcg = sum(d['bay_lw'][b] * d['bay_lcg'][b] for b in range(B))
    lw_vcg = sum(d['bay_lw'][b] * d['bay_vcg'][b] for b in range(B))
    lw_tcg = sum(d['bay_lw'][b] * d['bay_tcg'][b] for b in range(B))
    for p in range(1, P):
        dp = d['disp'][p - 1]
        add_row(f'lcg:{p}', d['min_lcg'][p - 1] * dp - lw_lcg, d['max_lcg'][p - 1] * dp - lw_lcg,
                [(W_idx[(p, l)], d['loc_lcg'][l - 1]) for l in range(1, L + 1)])
        add_row(f'vcg:{p}', None, d['max_vcg'][p - 1] * dp - lw_vcg,
                [(W_idx[(p, l)], d['loc_vcg'][l - 1]) for l in range(1, L + 1)])
        add_row(f'tcg:{p}', d['min_tcg'][p - 1] * dp - lw_tcg, d['max_tcg'][p - 1] * dp - lw_tcg,
                [(W_idx[(p, l)], d['loc_tcg'][l - 1]) for l in range(1, L + 1)])

    # 4. Longitudinal shear recurrence (C.12)-(C.13)
    for p in range(1, P):
        for b in range(1, B + 1):
            ents = [(S_idx[(p, b)], Fraction(1))]
            if b > 1:
                ents.append((S_idx[(p, b - 1)], Fraction(-1)))
            ents.extend((W_idx[(p, l)], Fraction(-1)) for l in bay_locs[b])
            rhs = d['bay_lw'][b - 1] - d['bay_buoy'][p - 1][b - 1]
            add_row(f'S_def:{p}:{b}', rhs, rhs, ents)

    # 5. Proven valid polyhedral hatch-overstowage inequalities (Theorems 3 & 4)
    for p in range(1, P + 1):
        tr_load = [t for t in TR if t[0] == p]
        tr_dis = [t for t in TR if t[1] == p]
        tr_ov = [t for t in TR if t[0] < p < t[1]]
        for l in over_with_under:
            lu = d['locs_under'][l - 1]
            rob_ov_o = sum(rob_on(p, l)) if (p < P and (p1_rob_ov or p > 1)) else 0
            if p < P:
                rn_u = rob_on(p, lu)
                rem_teu = max(Fraction(0), Fraction(d['cap_teu'][lu - 1]) - sum(rn_u[tau] * teu_f[tau] for tau in range(T)))
                rem_feu = max(Fraction(0), Fraction(d['cap_feu'][lu - 1] - sum(rn_u[tau] for tau in range(T) if is40[tau])))
                rem_r = max(Fraction(0), Fraction(d['cap_reefer'][lu - 1] - sum(rn_u[tau] for tau in range(T) if isR[tau])))
                rem_w = max(Fraction(0), d['cap_weight'][lu - 1] - sum(rn_u[tau] * wt_f[tau] for tau in range(T)))
                ents_t = [(x_idx[(t, tau, lu)], teu_f[tau]) for t in tr_load for tau in range(T) if (t, tau, lu) in x_idx]
                if ents_t:
                    add_row(f'act_lt:{p}:{l}', None, Fraction(0), ents_t + [(delta_idx[(p, l)], -rem_teu)])
                    ents_w = [(x_idx[(t, tau, lu)], wt_f[tau]) for t in tr_load for tau in range(T) if (t, tau, lu) in x_idx]
                    add_row(f'act_lw:{p}:{l}', None, Fraction(0), ents_w + [(delta_idx[(p, l)], -rem_w)])
                ents_f = [(x_idx[(t, tau, lu)], Fraction(1)) for t in tr_load for tau in range(T) if is40[tau] and (t, tau, lu) in x_idx]
                if ents_f:
                    add_row(f'act_lf:{p}:{l}', None, Fraction(0), ents_f + [(delta_idx[(p, l)], -rem_feu)])
                ents_r = [(x_idx[(t, tau, lu)], Fraction(1)) for t in tr_load for tau in range(T) if isR[tau] and (t, tau, lu) in x_idx]
                if ents_r:
                    add_row(f'act_lr:{p}:{l}', None, Fraction(0), ents_r + [(delta_idx[(p, l)], -rem_r)])
            if p > 1:
                rn_dis = rob_dis(p, lu)
                dis_teu = sum(rn_dis[tau] * teu_f[tau] for tau in range(T))
                dis_w = sum(rn_dis[tau] * wt_f[tau] for tau in range(T))
                ents_t = [(x_idx[(t, tau, lu)], teu_f[tau]) for t in tr_dis for tau in range(T) if (t, tau, lu) in x_idx]
                if ents_t or dis_teu > 0:
                    add_row(f'act_dt:{p}:{l}', None, -dis_teu, ents_t + [(delta_idx[(p, l)], -Fraction(d['cap_teu'][lu - 1]))])
                    ents_w = [(x_idx[(t, tau, lu)], wt_f[tau]) for t in tr_dis for tau in range(T) if (t, tau, lu) in x_idx]
                    add_row(f'act_dw:{p}:{l}', None, -dis_w, ents_w + [(delta_idx[(p, l)], -d['cap_weight'][lu - 1])])
                ents_f = [(x_idx[(t, tau, lu)], Fraction(1)) for t in tr_dis for tau in range(T) if is40[tau] and (t, tau, lu) in x_idx]
                dis_f = Fraction(sum(rn_dis[tau] for tau in range(T) if is40[tau]))
                if ents_f or dis_f > 0:
                    add_row(f'act_df:{p}:{l}', None, -dis_f, ents_f + [(delta_idx[(p, l)], -Fraction(d['cap_feu'][lu - 1]))])
                ents_r = [(x_idx[(t, tau, lu)], Fraction(1)) for t in tr_dis for tau in range(T) if isR[tau] and (t, tau, lu) in x_idx]
                dis_r = Fraction(sum(rn_dis[tau] for tau in range(T) if isR[tau]))
                if ents_r or dis_r > 0:
                    add_row(f'act_dr:{p}:{l}', None, -dis_r, ents_r + [(delta_idx[(p, l)], -Fraction(d['cap_reefer'][lu - 1]))])
            if rob_ov_o > 0:
                add_row(f'rob_ov:{p}:{l}', None, Fraction(0), [(delta_idx[(p, l)], Fraction(rob_ov_o)), (yO_idx[(p, l)], Fraction(-1))])
            ents2 = [(x_idx[(t, tau, l)], Fraction(1)) for t in tr_ov for tau in range(T) if (t, tau, l) in x_idx]
            if ents2:
                rn_o = rob_on(p, l)
                U_V = max(Fraction(0), Fraction(d['cap_teu'][l - 1]) - sum(rn_o[tau] * teu_f[tau] for tau in range(T)))
                add_row(f'mc_ov:{p}:{l}', None, U_V, ents2 + [(delta_idx[(p, l)], Fraction(rob_ov_o) + U_V), (yO_idx[(p, l)], Fraction(-1))])

    # 6. Crane makespan (C.16)
    for p in range(1, P + 1):
        tr_a = [t for t in TR if t[0] == p or t[1] == p]
        for b in range(1, B + 1):
            rob_a_b = Fraction(sum(sum(rob_dis(p, l)) for l in bay_locs[b]))
            ents = [(x_idx[(t, tau, l)], Fraction(-1)) for l in bay_locs[b] for t in tr_a for tau in range(T) if (t, tau, l) in x_idx] + [(A_idx[(p, b)], Fraction(1))]
            add_row(f'A_def:{p}:{b}', rob_a_b, rob_a_b, ents)
        for b1, b2 in d['bay_bins']:
            add_row(f'mk:{p}:{b1}:{b2}', None, Fraction(0), [(A_idx[(p, b1)], Fraction(1)), (A_idx[(p, b2)], Fraction(1)), (yT_idx[p], Fraction(-1))])

    meta = {
        'x_idx': x_idx, 'W_idx': W_idx, 'S_idx': S_idx, 'A_idx': A_idx,
        'yT_idx': yT_idx, 'delta_idx': delta_idx, 'yO_idx': yO_idx,
        'over_with_under': over_with_under,
    }
    return cols_lb, cols_ub, cols_c, rows, row_tags, meta


def _verify_dual_vector(d, dual_map, cT, cO, branch_fixings=None, mode='dual_bound', rob_convention='port1_ov'):
    """
    Verify an exact rational dual vector (dict[row_tag -> rational]) directly in the
    original 28-type formulation using Neumaier-Shcherbina safe dual bounding.
    Zero shortcuts: every Farkas infeasibility leaf MUST supply an explicit valid Farkas ray.
    """
    if not isinstance(dual_map, dict):
        _fail('dual_map must be a JSON object')
    cols_lb, cols_ub, cols_c, rows, row_tags, _ = build_canonical_28type_lp(
        d, cT=cT, cO=cO, branch_fixings=branch_fixings, rob_convention=rob_convention
    )

    tag_to_row = {t: i for i, t in enumerate(row_tags)}
    n_rows = len(rows)
    n_cols = len(cols_lb)

    y = [Fraction(0)] * n_rows
    for tag, raw_val in dual_map.items():
        if tag not in tag_to_row:
            _fail(f'Unknown row tag in dual certificate: {tag!r}')
        y[tag_to_row[tag]] = _frac(raw_val)

    dual_rhs = Fraction(0)
    for r_i, (lb, ub, _) in enumerate(rows):
        yi = y[r_i]
        if yi > 0:
            if lb is None:
                _fail(f'Positive dual {yi} on row {row_tags[r_i]} with no lower bound')
            dual_rhs += yi * lb
        elif yi < 0:
            if ub is None:
                _fail(f'Negative dual {yi} on row {row_tags[r_i]} with no upper bound')
            dual_rhs += yi * ub

    aty = [Fraction(0)] * n_cols
    for r_i, (_, _, ents) in enumerate(rows):
        yi = y[r_i]
        if yi == 0:
            continue
        for c_i, coeff in ents:
            aty[c_i] += yi * coeff

    rc_corr = Fraction(0)
    for c_i in range(n_cols):
        c_j = cols_c[c_i] if mode == 'dual_bound' else Fraction(0)
        rc = c_j - aty[c_i]
        if rc > 0:
            if cols_lb[c_i] is None:
                _fail(f'Positive reduced cost {rc} on column {c_i} with no finite lower bound')
            rc_corr += rc * cols_lb[c_i]
        elif rc < 0:
            if cols_ub[c_i] is None:
                _fail(f'Negative reduced cost {rc} on unbounded column {c_i}')
            rc_corr += rc * cols_ub[c_i]

    val = dual_rhs + rc_corr
    if mode == 'farkas_infeas':
        if val <= 0:
            _fail(f'Farkas infeasibility ray failed: certified margin {val} <= 0')
    return val


def verify_bb_tree(d, tree, cT, cO, rob_convention='port1_ov'):
    """
    Verify an exact binary Branch-and-Bound proof tree over delta_{p,l} in {0, 1}.
    Returns (global_exact_lb: Fraction, n_leaves: int, n_infeas: int).
    """
    P = d['n_ports']
    over_set = set(l for l in d['locs_over'] if d['locs_under'][l - 1] > 0)

    def walk(node, fixings):
        if not isinstance(node, dict):
            _fail('Tree node must be a dict')
        ntype = node.get('type')
        if ntype == 'branch':
            var = node.get('var')
            if not (isinstance(var, list) and len(var) == 2 and all(isinstance(x, int) and not isinstance(x, bool) for x in var)):
                _fail(f'Invalid branch var: {var!r}')
            p, l = var
            if not (1 <= p <= P and l in over_set):
                _fail(f'Branch var ({p}, {l}) out of domain')
            if (p, l) in fixings:
                _fail(f'Duplicate branch on already-fixed variable ({p}, {l})')
            if 'child_0' not in node or 'child_1' not in node:
                _fail(f'Branch node on ({p}, {l}) missing child_0 or child_1')
            f0 = dict(fixings); f0[(p, l)] = 0
            f1 = dict(fixings); f1[(p, l)] = 1
            lb0, nl0, ni0 = walk(node['child_0'], f0)
            lb1, nl1, ni1 = walk(node['child_1'], f1)
            if lb0 is None:
                glb = lb1
            elif lb1 is None:
                glb = lb0
            else:
                glb = min(lb0, lb1)
            return glb, nl0 + nl1, ni0 + ni1
        elif ntype == 'leaf_dual':
            if 'claimed_lb' not in node:
                _fail('leaf_dual missing required claimed_lb')
            lb = _verify_dual_vector(
                d, node.get('dual'), cT, cO, branch_fixings=fixings, mode='dual_bound', rob_convention=rob_convention
            )
            clb = _frac(node['claimed_lb'])
            if lb < clb:
                _fail(f'Leaf dual bound {lb} < claimed_lb {clb}')
            return lb, 1, 0
        elif ntype == 'leaf_infeas':
            _verify_dual_vector(
                d, node.get('farkas_dual'), cT, cO, branch_fixings=fixings, mode='farkas_infeas', rob_convention=rob_convention
            )
            return None, 1, 1
        else:
            _fail(f'Unknown tree node type: {ntype!r}')

    glb, n_leaves, n_infeas = walk(tree, {})
    if glb is None:
        _fail('All leaves infeasible — tree claims instance is infeasible')
    return glb, n_leaves, n_infeas


def verify_primal_28type(d, primal_obj, cT, cO, require_integer_x=True, rob_convention='port1_ov'):
    """
    Independently verify a primal solution directly in the ORIGINAL 28-type space
    against EVERY constraint (C.2)-(C.16) in exact Fraction arithmetic (zero tolerance).
    """
    if rob_convention not in ('port1_ov', 'literal_c3'):
        _fail(f'Unknown rob_convention: {rob_convention!r}')
    p1_rob_ov = (rob_convention == 'port1_ov')
    if not isinstance(primal_obj, dict):
        _fail('primal must be a JSON object')
    P = d['n_ports']
    L = d['n_locs']
    B = d['n_bays']
    T = d['n_types']
    TR = [(o, dest) for o in range(1, P + 1) for dest in range(o + 1, P + 1)]
    TR_set = set(TR)
    teu_f = [Fraction(1) if ct[0] == 20 else Fraction(2) for ct in d['ctypes']]
    is40 = [ct[0] == 40 for ct in d['ctypes']]
    isR = [ct[2] in ('RC', 'HR') for ct in d['ctypes']]
    wt_f = [ct[1] for ct in d['ctypes']]
    over_with_under = [l for l in d['locs_over'] if d['locs_under'][l - 1] > 0]
    over_set = set(over_with_under)
    bay_locs = {b: [] for b in range(1, B + 1)}
    for l in range(1, L + 1):
        bay_locs[d['loc_bay'][l - 1]].append(l)

    x_map = {}
    seen_x_keys = set()
    x_entries = primal_obj.get('x')
    if not isinstance(x_entries, list):
        _fail('primal.x must be a list')
    for rec in x_entries:
        if not (isinstance(rec, list) and len(rec) == 5):
            _fail(f'Invalid x entry: {rec!r}')
        o, dest, tau, l, raw_v = rec
        if not all(isinstance(z, int) and not isinstance(z, bool) for z in (o, dest, tau, l)):
            _fail(f'Non-integer indices in x entry: {rec!r}')
        if (o, dest) not in TR_set or not (0 <= tau < T) or not (1 <= l <= L):
            _fail(f'Out-of-range indices in x entry: {rec!r}')
        if require_integer_x:
            if not (isinstance(raw_v, int) and not isinstance(raw_v, bool)):
                _fail(f'Non-integer x value when integer required: {raw_v!r}')
            v = Fraction(raw_v)
        else:
            v = _frac(raw_v)
        if v < 0:
            _fail(f'Negative x value: {v}')
        key = ((o, dest), tau, l)
        if key in seen_x_keys:
            _fail(f'Duplicate x entry for {key}')
        seen_x_keys.add(key)
        if v > 0:
            x_map[key] = v

    raw_delta = primal_obj.get('delta')
    if not isinstance(raw_delta, dict):
        _fail('primal.delta must be a dict')
    delta = {}
    for p in range(1, P + 1):
        for l in over_with_under:
            k = f'{p}:{l}'
            if k not in raw_delta:
                _fail(f'Missing delta entry {k}')
            dv = raw_delta[k]
            if not (isinstance(dv, int) and not isinstance(dv, bool) and dv in (0, 1)):
                _fail(f'Non-binary delta value for {k}: {dv!r}')
            delta[(p, l)] = dv

    dem_sum = {(t, tau): Fraction(0) for t in TR for tau in range(T)}
    for (t, tau, l), v in x_map.items():
        dem_sum[(t, tau)] += v
    for t in TR:
        for tau in range(T):
            if dem_sum[(t, tau)] != Fraction(d['demands'][t][tau]):
                _fail(f'Demand mismatch at leg={t} tau={tau}: got {dem_sum[(t, tau)]}, expected {d["demands"][t][tau]}')

    lw_lcg = sum(d['bay_lw'][b] * d['bay_lcg'][b] for b in range(B))
    lw_vcg = sum(d['bay_lw'][b] * d['bay_vcg'][b] for b in range(B))
    lw_tcg = sum(d['bay_lw'][b] * d['bay_tcg'][b] for b in range(B))

    onboard_teu = {(p, l): Fraction(0) for p in range(1, P) for l in range(1, L + 1)}
    onboard_feu = {(p, l): Fraction(0) for p in range(1, P) for l in range(1, L + 1)}
    onboard_r   = {(p, l): Fraction(0) for p in range(1, P) for l in range(1, L + 1)}
    onboard_w   = {(p, l): Fraction(0) for p in range(1, P) for l in range(1, L + 1)}
    active_loc  = {(p, l): Fraction(0) for p in range(1, P + 1) for l in range(1, L + 1)}
    overstow_x  = {(p, l): Fraction(0) for p in range(1, P + 1) for l in over_with_under}

    for (t, tau, l), v in x_map.items():
        o, dest = t
        active_loc[(o, l)] += v
        active_loc[(dest, l)] += v
        for p in range(o, dest):
            onboard_teu[(p, l)] += v * teu_f[tau]
            if is40[tau]:
                onboard_feu[(p, l)] += v
            if isR[tau]:
                onboard_r[(p, l)] += v
            onboard_w[(p, l)] += v * wt_f[tau]
            if p > o and l in over_set:
                overstow_x[(p, l)] += v

    rob_ov_loc = {(p, l): Fraction(0) for p in range(1, P + 1) for l in over_with_under}
    for dest in range(2, P + 1):
        for l in range(1, L + 1):
            arr = d['rob'][(dest, l)]
            tot_cnt = sum(arr)
            if tot_cnt == 0:
                continue
            active_loc[(dest, l)] += Fraction(tot_cnt)
            r_teu = sum(arr[tau] * teu_f[tau] for tau in range(T))
            r_feu = Fraction(sum(arr[tau] for tau in range(T) if is40[tau]))
            r_r   = Fraction(sum(arr[tau] for tau in range(T) if isR[tau]))
            r_w   = sum(arr[tau] * wt_f[tau] for tau in range(T))
            for p in range(1, dest):
                onboard_teu[(p, l)] += r_teu
                onboard_feu[(p, l)] += r_feu
                onboard_r[(p, l)] += r_r
                onboard_w[(p, l)] += r_w
                if l in over_set and (p1_rob_ov or p > 1):
                    rob_ov_loc[(p, l)] += Fraction(tot_cnt)

    for p in range(1, P):
        m_lcg = lw_lcg
        m_vcg = lw_vcg
        m_tcg = lw_tcg
        for l in range(1, L + 1):
            if onboard_teu[(p, l)] > Fraction(d['cap_teu'][l - 1]):
                _fail(f'TEU capacity violated at p={p}, l={l}: {onboard_teu[(p, l)]} > {d["cap_teu"][l - 1]}')
            if onboard_feu[(p, l)] > Fraction(d['cap_feu'][l - 1]):
                _fail(f'FEU capacity violated at p={p}, l={l}: {onboard_feu[(p, l)]} > {d["cap_feu"][l - 1]}')
            if onboard_r[(p, l)] > Fraction(d['cap_reefer'][l - 1]):
                _fail(f'Reefer capacity violated at p={p}, l={l}: {onboard_r[(p, l)]} > {d["cap_reefer"][l - 1]}')
            if onboard_w[(p, l)] > d['cap_weight'][l - 1]:
                _fail(f'Weight capacity violated at p={p}, l={l}: {onboard_w[(p, l)]} > {d["cap_weight"][l - 1]}')
            w_pl = onboard_w[(p, l)]
            m_lcg += w_pl * d['loc_lcg'][l - 1]
            m_vcg += w_pl * d['loc_vcg'][l - 1]
            m_tcg += w_pl * d['loc_tcg'][l - 1]
        dp = d['disp'][p - 1]
        if m_lcg < d['min_lcg'][p - 1] * dp or m_lcg > d['max_lcg'][p - 1] * dp:
            _fail(f'LCG stability violated at p={p}')
        if m_vcg > d['max_vcg'][p - 1] * dp:
            _fail(f'VCG stability violated at p={p}')
        if m_tcg < d['min_tcg'][p - 1] * dp or m_tcg > d['max_tcg'][p - 1] * dp:
            _fail(f'TCG stability violated at p={p}')
        cum_shear = Fraction(0)
        for b in range(1, B + 1):
            bay_cargo_w = sum(onboard_w[(p, l)] for l in bay_locs[b])
            cum_shear += d['bay_lw'][b - 1] + bay_cargo_w - d['bay_buoy'][p - 1][b - 1]
            if cum_shear < d['bay_min_shear'][b - 1] or cum_shear > d['bay_max_shear'][b - 1]:
                _fail(f'Shear violated at p={p}, b={b}')

    tot_ho = Fraction(0)
    for p in range(1, P + 1):
        for l in over_with_under:
            lu = d['locs_under'][l - 1]
            if active_loc[(p, lu)] > 0 and delta[(p, l)] != 1:
                _fail(f'Hatch indicator violated at p={p}, l={l}')
            if delta[(p, l)] == 1:
                tot_ho += rob_ov_loc[(p, l)] + overstow_x[(p, l)]

    tot_mk = Fraction(0)
    for p in range(1, P + 1):
        bay_act = {b: sum(active_loc[(p, l)] for l in bay_locs[b]) for b in range(1, B + 1)}
        mk_p = max(bay_act[b1] + bay_act[b2] for b1, b2 in d['bay_bins'])
        tot_mk += mk_p

    exact_obj = cT * tot_mk + cO * tot_ho
    if 'claimed_obj' in primal_obj:
        cobj = _frac(primal_obj['claimed_obj'])
        if exact_obj > cobj:
            _fail(f'Exact primal objective {exact_obj} > claimed_obj {cobj}')
    return exact_obj, tot_mk, tot_ho


def verify_certificate_dict(
    cert,
    instance_dir,
    expected_cT=Fraction(1),
    expected_cO=Fraction(100),
    expected_rob_convention='port1_ov',
    require_integer_x=True,
):
    if instance_dir is None or not os.path.isdir(instance_dir):
        _fail('Valid --instance-dir is strictly required (instance_path fallback is disabled)')

    if not isinstance(cert, dict):
        _fail('Certificate root must be a JSON object')

    inst_name = cert.get('instance')
    if not isinstance(inst_name, str) or not inst_name:
        _fail('Missing instance name')
    if inst_name not in OFFICIAL_DTU_SHA256:
        _fail(f'Instance {inst_name!r} is not in the official 162-instance DTU 10.11583/DTU.22293412 manifest')
    if os.path.basename(inst_name) != inst_name or '/' in inst_name or '\\' in inst_name:
        _fail(f'Illegal path characters in instance name: {inst_name!r}')

    inst_path = os.path.join(instance_dir, inst_name)
    if not os.path.isfile(inst_path):
        _fail(f'Instance file not found: {inst_path!r}')

    official_sha = OFFICIAL_DTU_SHA256[inst_name]
    cert_sha = cert.get('instance_sha256')
    if not isinstance(cert_sha, str) or len(cert_sha) != 64:
        _fail('Missing or malformed instance_sha256')
    if cert_sha != official_sha:
        _fail(f'Certificate SHA-256 does not match official DTU manifest for {inst_name}: cert={cert_sha}, official={official_sha}')
    with open(inst_path, 'rb') as raw_f:
        raw_bytes = raw_f.read()
    actual_sha = hashlib.sha256(raw_bytes).hexdigest()
    if actual_sha != official_sha:
        _fail(f'Disk file SHA-256 mismatch against official DTU manifest for {inst_name}: disk={actual_sha}, official={official_sha}')

    if 'cT' not in cert or 'cO' not in cert:
        _fail('Certificate missing required objective weights cT or cO')
    cT = _frac(cert['cT'])
    cO = _frac(cert['cO'])
    if cT <= 0 or cO < 0:
        _fail(f'Invalid objective weights cT={cT}, cO={cO}')
    exp_cT = _frac(expected_cT)
    exp_cO = _frac(expected_cO)
    if cT != exp_cT or cO != exp_cO:
        _fail(f'Certificate objective weights (cT={cT}, cO={cO}) != expected (cT={exp_cT}, cO={exp_cO})')

    rob_conv = cert.get('rob_convention')
    if rob_conv not in ('port1_ov', 'literal_c3'):
        _fail(f'Missing or invalid rob_convention in certificate: {rob_conv!r}')
    if rob_conv != expected_rob_convention:
        _fail(f'Certificate rob_convention={rob_conv!r} != expected {expected_rob_convention!r}')

    d = parse_dtu_instance_bytes(raw_bytes)
    ctype = cert.get('certificate_type')
    result = {
        'instance': inst_name,
        'certificate_type': ctype,
        'rob_convention': rob_conv,
        'cT': str(cT),
        'cO': str(cO),
        'require_integer_x': bool(require_integer_x),
        'sha256_ok': True,
    }

    if ctype == 'root_dual':
        if 'claimed_lb' not in cert:
            _fail('root_dual certificate missing required claimed_lb')
        lb = _verify_dual_vector(d, cert.get('dual'), cT, cO, branch_fixings=None, mode='dual_bound', rob_convention=rob_conv)
        clb = _frac(cert['claimed_lb'])
        if lb < clb:
            _fail(f'Certified dual bound {lb} < claimed_lb {clb}')
        result['certified_lb'] = float(lb)
        result['certified_lb_exact'] = f'{lb.numerator}/{lb.denominator}'
    elif ctype == 'bb_tree':
        if 'claimed_lb' not in cert:
            _fail('bb_tree certificate missing required claimed_lb')
        glb, n_leaves, n_infeas = verify_bb_tree(d, cert.get('tree'), cT, cO, rob_convention=rob_conv)
        clb = _frac(cert['claimed_lb'])
        if glb < clb:
            _fail(f'Certified tree bound {glb} < claimed_lb {clb}')
        result['certified_lb'] = float(glb)
        result['certified_lb_exact'] = f'{glb.numerator}/{glb.denominator}'
        result['n_leaves'] = n_leaves
        result['n_infeas_leaves'] = n_infeas
        if 'primal' in cert and cert['primal'] is not None:
            pobj, pmk, pho = verify_primal_28type(
                d, cert['primal'], cT, cO, require_integer_x=require_integer_x, rob_convention=rob_conv
            )
            if pobj < glb:
                _fail(f'INCONSISTENT CERTIFICATE: primal {pobj} < certified dual LB {glb}')
            result['certified_primal'] = float(pobj)
            result['certified_primal_exact'] = f'{pobj.numerator}/{pobj.denominator}'
            result['certified_gap_pct'] = float((pobj - glb) / pobj * 100) if pobj > 0 else 0.0
    elif ctype == 'primal_28type':
        pobj, pmk, pho = verify_primal_28type(
            d, cert['primal'], cT, cO, require_integer_x=require_integer_x, rob_convention=rob_conv
        )
        result['certified_primal'] = float(pobj)
        result['certified_primal_exact'] = f'{pobj.numerator}/{pobj.denominator}'
        result['certified_mk'] = float(pmk)
        result['certified_mk_exact'] = f'{pmk.numerator}/{pmk.denominator}'
        result['certified_ho'] = float(pho)
        result['certified_ho_exact'] = f'{pho.numerator}/{pho.denominator}'
        if 'dual' in cert and cert['dual'] is not None:
            lb = _verify_dual_vector(d, cert['dual'], cT, cO, branch_fixings=None, mode='dual_bound', rob_convention=rob_conv)
            if pobj < lb:
                _fail(f'INCONSISTENT CERTIFICATE: primal {pobj} < certified dual LB {lb}')
            result['certified_lb'] = float(lb)
            result['certified_lb_exact'] = f'{lb.numerator}/{lb.denominator}'
            result['certified_gap_pct'] = float((pobj - lb) / pobj * 100) if pobj > 0 else 0.0
    else:
        _fail(f'Unknown certificate_type: {ctype!r}')

    return result


def verify_certificate_file(
    cert_path,
    instance_dir,
    expected_cT=Fraction(1),
    expected_cO=Fraction(100),
    expected_rob_convention='port1_ov',
    require_integer_x=True,
):
    if instance_dir is None or not os.path.isdir(instance_dir):
        _fail('Valid --instance-dir is strictly required (instance_path fallback is disabled)')

    if cert_path.endswith('.gz'):
        with gzip.open(cert_path, 'rt', encoding='utf-8') as f:
            cert = json.load(f)
    else:
        with open(cert_path, 'r', encoding='utf-8') as f:
            cert = json.load(f)

    return verify_certificate_dict(
        cert,
        instance_dir=instance_dir,
        expected_cT=expected_cT,
        expected_cO=expected_cO,
        expected_rob_convention=expected_rob_convention,
        require_integer_x=require_integer_x,
    )


def _verify_one_worker(task):
    cp, inst_dir, exp_cT, exp_cO, rob_conv, req_int_x = task
    return cp, verify_certificate_file(
        cp,
        instance_dir=inst_dir,
        expected_cT=exp_cT,
        expected_cO=exp_cO,
        expected_rob_convention=rob_conv,
        require_integer_x=req_int_x,
    )


def _finite_float(rec, key, inst_label):
    if key not in rec or rec[key] is None or isinstance(rec[key], bool):
        _fail(f'Summary JSON missing numeric {key!r} for {inst_label}')
    val = float(rec[key])
    if not math.isfinite(val):
        _fail(f'Summary JSON non-finite {key!r}={rec[key]!r} for {inst_label}')
    return val


def _parse_dtu_filename_meta(inst_name):
    parts = inst_name.replace('.txt', '').split('_')
    if len(parts) != 5:
        _fail(f'Unexpected official DTU filename structure: {inst_name!r}')
    return {
        'vessel': parts[0],
        'ports': int(parts[1]),
        'rob_pct': int(parts[2]),
        'util_pct': int(parts[3]),
        'seed': int(parts[4]),
    }


def verify_root_cert_for_instance(
    root_cert_path,
    expected_instance,
    instance_dir,
    expected_cT=Fraction(1),
    expected_cO=Fraction(100),
    expected_rob_convention='port1_ov',
    require_integer_x=True,
):
    """Verify a root_dual certificate and strictly enforce its instance identity and type."""
    if not os.path.isfile(root_cert_path):
        _fail(f'Root certificate not found for B&B root cross-check: {root_cert_path!r}')
    rres = verify_certificate_file(
        root_cert_path,
        instance_dir=instance_dir,
        expected_cT=expected_cT,
        expected_cO=expected_cO,
        expected_rob_convention=expected_rob_convention,
        require_integer_x=require_integer_x,
    )
    if rres['instance'] != expected_instance:
        _fail(
            f'Root certificate instance mismatch for {expected_instance}: '
            f'file {os.path.basename(root_cert_path)!r} certifies {rres["instance"]!r}'
        )
    if rres['certificate_type'] != 'root_dual':
        _fail(
            f'Root certificate type mismatch for {expected_instance}: '
            f'expected root_dual, got {rres["certificate_type"]!r}'
        )
    return rres


_ALLOWED_SUMMARY_KEYS = {
    'root_dual': frozenset({
        'instance', 'vessel', 'ports', 'rob_pct', 'util_pct', 'seed', 'sha256',
        'std_lp', 'tight_lp', 'ns_certified_lb', 'ns_exact_frac', 'ns_loss',
        'primal_ub', 'std_gap_pct', 'dk12_gap_pct', 'lp_gain_pct', 'frac_p1',
        't_std', 't_tight', 't_cert', 't_ub', 'cert_file',
        'certificate_type', 'rob_convention', 'cT', 'cO', 'sha256_ok',
    }),
    'bb_tree': frozenset({
        'instance', 'root_ns_lb', 'tree_ns_lb', 'tree_exact_frac', 'best_ub',
        'root_gap_pct', 'tree_gap_pct', 'gap_under_001pct', 'n_leaves',
        'n_infeas_leaves', 'time_s', 'tree_file',
        'certificate_type', 'rob_convention', 'cT', 'cO', 'sha256_ok',
    }),
    'primal_28type': frozenset({
        'instance', 'certificate_type', 'rob_convention', 'cT', 'cO',
        'require_integer_x', 'sha256_ok', 'certified_primal', 'certified_primal_exact',
        'certified_mk', 'certified_mk_exact', 'certified_ho', 'certified_ho_exact',
        'certified_lb', 'certified_lb_exact', 'certified_gap_pct', 'time_s', 'cert_file',
    }),
}


def check_summary_record(
    res,
    srec,
    summary_meta=None,
    expected_rob_convention='port1_ov',
    expected_cT=Fraction(1),
    expected_cO=Fraction(100),
    verified_root_lb=None,
    verified_root_res=None,
    expected_summary_count=None,
):
    """
    Strictly cross-check a verified certificate result `res` against its published summary
    record `srec` and top-level `summary_meta`. Enforces strict family-specific field
    allowlists, positive denominators, exact rational & float consistency, root-witness
    binding (identity, type, convention, and weights), and configuration fields.
    """
    inst = res['instance']
    ctype = res['certificate_type']
    if ctype not in _ALLOWED_SUMMARY_KEYS:
        _fail(f'Unsupported certificate_type for summary check: {ctype!r}')
    if res.get('sha256_ok') is not True:
        _fail(f'Verified result sha256_ok={res.get("sha256_ok")!r} is not True for {inst}')
    if res.get('rob_convention') != expected_rob_convention:
        _fail(
            f'Verified result rob_convention={res.get("rob_convention")!r} '
            f'!= expected {expected_rob_convention!r} for {inst}'
        )
    if 'cT' not in res or _frac(res['cT']) != _frac(expected_cT):
        _fail(f'Verified result cT={res.get("cT")!r} != expected {expected_cT} for {inst}')
    if 'cO' not in res or _frac(res['cO']) != _frac(expected_cO):
        _fail(f'Verified result cO={res.get("cO")!r} != expected {expected_cO} for {inst}')
    if srec.get('instance') != inst:
        _fail(f'Summary row instance={srec.get("instance")!r} != verified {inst!r}')
    if 'certificate_type' in srec and srec['certificate_type'] != ctype:
        _fail(f'Summary row certificate_type={srec["certificate_type"]!r} != verified {ctype!r} for {inst}')
    if 'sha256_ok' in srec and srec['sha256_ok'] is not True:
        _fail(f'Summary row sha256_ok={srec["sha256_ok"]!r} is not True for {inst}')
    extra_keys = set(srec.keys()) - _ALLOWED_SUMMARY_KEYS[ctype]
    if extra_keys:
        _fail(
            f'Summary row for {ctype} {inst} contains unsupported/foreign field(s): '
            f'{sorted(extra_keys)}'
        )

    if isinstance(summary_meta, dict):
        if 'rob_convention' in summary_meta and summary_meta['rob_convention'] != expected_rob_convention:
            _fail(
                f'Summary metadata rob_convention={summary_meta["rob_convention"]!r} '
                f'!= expected {expected_rob_convention!r}'
            )
        if 'cT' in summary_meta and _frac(summary_meta['cT']) != _frac(expected_cT):
            _fail(f'Summary metadata cT={summary_meta["cT"]!r} != expected {expected_cT}')
        if 'cO' in summary_meta and _frac(summary_meta['cO']) != _frac(expected_cO):
            _fail(f'Summary metadata cO={summary_meta["cO"]!r} != expected {expected_cO}')
        if expected_summary_count is not None:
            for ck in ('n_instances', 'n_verified'):
                if ck in summary_meta and (isinstance(summary_meta[ck], bool) or summary_meta[ck] != expected_summary_count):
                    _fail(
                        f'Summary metadata {ck}={summary_meta[ck]!r} != row count {expected_summary_count}'
                    )
    if 'rob_convention' in srec and srec['rob_convention'] != expected_rob_convention:
        _fail(f'Summary row rob_convention={srec["rob_convention"]!r} != expected {expected_rob_convention!r} for {inst}')
    if 'cT' in srec and _frac(srec['cT']) != _frac(expected_cT):
        _fail(f'Summary row cT={srec["cT"]!r} != expected {expected_cT} for {inst}')
    if 'cO' in srec and _frac(srec['cO']) != _frac(expected_cO):
        _fail(f'Summary row cO={srec["cO"]!r} != expected {expected_cO} for {inst}')
    if 'require_integer_x' in srec and (
        not isinstance(srec['require_integer_x'], bool) or srec['require_integer_x'] != bool(res['require_integer_x'])
    ):
        _fail(
            f'Summary row require_integer_x={srec["require_integer_x"]!r} '
            f'!= verified {res["require_integer_x"]!r} for {inst}'
        )
    if 'sha256' in srec and srec['sha256'] != OFFICIAL_DTU_SHA256[inst]:
        _fail(f'Summary row sha256 mismatch against official manifest for {inst}')

    fn_meta = _parse_dtu_filename_meta(inst)
    for mk, mv in fn_meta.items():
        if mk in srec and (isinstance(srec[mk], bool) or srec[mk] != mv):
            _fail(f'Summary row {mk}={srec[mk]!r} != official filename value {mv!r} for {inst}')

    if verified_root_res is not None:
        if not isinstance(verified_root_res, dict):
            _fail('verified_root_res must be a dict')
        if verified_root_res.get('instance') != inst:
            _fail(
                f'Verified root witness instance={verified_root_res.get("instance")!r} '
                f'!= B&B instance {inst!r}'
            )
        if verified_root_res.get('certificate_type') != 'root_dual':
            _fail(
                f'Verified root witness certificate_type={verified_root_res.get("certificate_type")!r} '
                f'!= root_dual for {inst}'
            )
        if verified_root_res.get('rob_convention') != expected_rob_convention:
            _fail(
                f'Verified root witness rob_convention={verified_root_res.get("rob_convention")!r} '
                f'!= expected {expected_rob_convention!r} for {inst}'
            )
        if 'cT' not in verified_root_res or _frac(verified_root_res['cT']) != _frac(expected_cT):
            _fail(f'Verified root witness cT={verified_root_res.get("cT")!r} != expected {expected_cT} for {inst}')
        if 'cO' not in verified_root_res or _frac(verified_root_res['cO']) != _frac(expected_cO):
            _fail(f'Verified root witness cO={verified_root_res.get("cO")!r} != expected {expected_cO} for {inst}')
        verified_root_lb = verified_root_res['certified_lb']
    if ctype == 'root_dual':
        exp_frac = srec.get('ns_exact_frac')
        if not exp_frac or _frac(res['certified_lb_exact']) != _frac(exp_frac):
            _fail(f'Summary JSON exact fraction mismatch for {inst}: verified {res["certified_lb_exact"]} != published {exp_frac}')
        pub_lb = _finite_float(srec, 'ns_certified_lb', inst)
        if abs(res['certified_lb'] - pub_lb) > 1e-12:
            _fail(f'Summary JSON float LB mismatch for {inst}: verified {res["certified_lb"]} != published {pub_lb}')
        std_lp = _finite_float(srec, 'std_lp', inst)
        if std_lp <= 0:
            _fail(f'Summary JSON non-positive std_lp={std_lp} for {inst}')
        tight_lp = _finite_float(srec, 'tight_lp', inst)
        if tight_lp <= 0:
            _fail(f'Summary JSON non-positive tight_lp={tight_lp} for {inst}')
        pub_gain = _finite_float(srec, 'lp_gain_pct', inst)
        calc_gain = (pub_lb - std_lp) / std_lp * 100.0
        if abs(pub_gain - calc_gain) > 1e-6:
            _fail(f'Summary JSON lp_gain_pct arithmetic mismatch for {inst}: {pub_gain} != {calc_gain}')
        pub_loss = _finite_float(srec, 'ns_loss', inst)
        if abs(pub_loss - (tight_lp - pub_lb)) > 1e-9:
            _fail(f'Summary JSON ns_loss arithmetic mismatch for {inst}: {pub_loss} != {tight_lp - pub_lb}')
        pub_ub = _finite_float(srec, 'primal_ub', inst)
        if pub_ub <= 0:
            _fail(f'Summary JSON non-positive primal_ub={pub_ub} for {inst}')
        if pub_ub < pub_lb - 1e-5:
            _fail(f'Summary JSON inconsistent primal_ub < ns_certified_lb for {inst}: {pub_ub} < {pub_lb}')
        if pub_ub < std_lp - 1e-5:
            _fail(f'Summary JSON inconsistent primal_ub < std_lp for {inst}: {pub_ub} < {std_lp}')
        pub_gap = _finite_float(srec, 'dk12_gap_pct', inst)
        calc_gap = (pub_ub - pub_lb) / pub_ub * 100.0
        if abs(pub_gap - calc_gap) > 1e-6:
            _fail(f'Summary JSON dk12_gap_pct arithmetic mismatch for {inst}: {pub_gap} != {calc_gap}')
        pub_std_gap = _finite_float(srec, 'std_gap_pct', inst)
        calc_std_gap = (pub_ub - std_lp) / pub_ub * 100.0
        if abs(pub_std_gap - calc_std_gap) > 1e-6:
            _fail(f'Summary JSON std_gap_pct arithmetic mismatch for {inst}: {pub_std_gap} != {calc_std_gap}')
    elif ctype == 'bb_tree':
        exp_frac = srec.get('tree_exact_frac')
        if not exp_frac or _frac(res['certified_lb_exact']) != _frac(exp_frac):
            _fail(f'Summary JSON exact fraction mismatch for {inst}: verified {res["certified_lb_exact"]} != published {exp_frac}')
        pub_lb = _finite_float(srec, 'tree_ns_lb', inst)
        if abs(res['certified_lb'] - pub_lb) > 1e-12:
            _fail(f'Summary JSON float LB mismatch for {inst}: verified {res["certified_lb"]} != published {pub_lb}')
        nl_pub = srec.get('n_leaves')
        ni_pub = srec.get('n_infeas_leaves')
        if (
            not isinstance(nl_pub, int) or isinstance(nl_pub, bool)
            or not isinstance(ni_pub, int) or isinstance(ni_pub, bool)
            or nl_pub != res['n_leaves'] or ni_pub != res['n_infeas_leaves']
        ):
            _fail(
                f'Summary JSON tree leaf/infeas count mismatch for {inst}: '
                f'verified ({res["n_leaves"]}, {res["n_infeas_leaves"]}) != '
                f'published ({nl_pub!r}, {ni_pub!r})'
            )
        pub_ub = _finite_float(srec, 'best_ub', inst)
        if pub_ub <= 0:
            _fail(f'Summary JSON non-positive best_ub={pub_ub} for {inst}')
        if pub_ub < pub_lb - 1e-5:
            _fail(f'Summary JSON inconsistent best_ub < tree_ns_lb for {inst}: {pub_ub} < {pub_lb}')
        pub_root_lb = _finite_float(srec, 'root_ns_lb', inst)
        if pub_root_lb <= 0:
            _fail(f'Summary JSON non-positive root_ns_lb={pub_root_lb} for {inst}')
        if pub_root_lb > pub_lb + 1e-9:
            _fail(f'Summary JSON inconsistent root_ns_lb > tree_ns_lb for {inst}: {pub_root_lb} > {pub_lb}')
        if pub_ub < pub_root_lb - 1e-5:
            _fail(f'Summary JSON inconsistent best_ub < root_ns_lb for {inst}: {pub_ub} < {pub_root_lb}')
        if verified_root_lb is not None and abs(pub_root_lb - float(verified_root_lb)) > 1e-12:
            _fail(
                f'Summary JSON root_ns_lb mismatch against verified root certificate for {inst}: '
                f'published {pub_root_lb} != verified root {float(verified_root_lb)}'
            )
        pub_root_gap = _finite_float(srec, 'root_gap_pct', inst)
        calc_root_gap = max(0.0, (pub_ub - pub_root_lb) / pub_ub * 100.0)
        if abs(pub_root_gap - calc_root_gap) > 1e-6:
            _fail(f'Summary JSON root_gap_pct arithmetic mismatch for {inst}: {pub_root_gap} != {calc_root_gap}')
        pub_gap = _finite_float(srec, 'tree_gap_pct', inst)
        calc_gap = max(0.0, (pub_ub - pub_lb) / pub_ub * 100.0)
        if abs(pub_gap - calc_gap) > 1e-6:
            _fail(f'Summary JSON tree_gap_pct arithmetic mismatch for {inst}: {pub_gap} != {calc_gap}')
        if 'gap_under_001pct' not in srec or not isinstance(srec['gap_under_001pct'], bool):
            _fail(f'Summary JSON missing boolean gap_under_001pct for {inst}')
        if srec['gap_under_001pct'] != (pub_gap < 0.01):
            _fail(f'Summary JSON gap_under_001pct mismatch for {inst}')
    elif ctype == 'primal_28type':
        for exact_k, float_k in (
            ('certified_primal_exact', 'certified_primal'),
            ('certified_mk_exact', 'certified_mk'),
            ('certified_ho_exact', 'certified_ho'),
        ):
            pub_exact = srec.get(exact_k)
            if not pub_exact or _frac(res[exact_k]) != _frac(pub_exact):
                _fail(f'Summary JSON exact {exact_k} mismatch for {inst}: verified {res[exact_k]} != published {pub_exact}')
            pub_f = _finite_float(srec, float_k, inst)
            if abs(res[float_k] - pub_f) > 1e-12:
                _fail(f'Summary JSON float {float_k} mismatch for {inst}: verified {res[float_k]} != published {pub_f}')
        summary_claims_dual = any(
            (k in srec and srec[k] is not None) for k in ('certified_lb', 'certified_lb_exact', 'certified_gap_pct')
        )
        if summary_claims_dual or ('certified_lb_exact' in res):
            if 'certified_lb_exact' not in res:
                _fail(f'Certificate for {inst} omits required dual proof for summary dual/gap claim')
            pub_lb_ex = srec.get('certified_lb_exact')
            if not pub_lb_ex or _frac(res['certified_lb_exact']) != _frac(pub_lb_ex):
                _fail(f'Summary JSON exact certified_lb_exact mismatch for {inst}: verified {res["certified_lb_exact"]} != published {pub_lb_ex}')
            pub_lb = _finite_float(srec, 'certified_lb', inst)
            if abs(res['certified_lb'] - pub_lb) > 1e-12:
                _fail(f'Summary JSON float certified_lb mismatch for {inst}: {res["certified_lb"]} != {pub_lb}')
            pub_gap = _finite_float(srec, 'certified_gap_pct', inst)
            if abs(res['certified_gap_pct'] - pub_gap) > 1e-9:
                _fail(f'Summary JSON certified_gap_pct mismatch for {inst}: {res["certified_gap_pct"]} != {pub_gap}')
    else:
        _fail(f'Unsupported certificate_type for summary check: {ctype!r}')


def main():
    ap = argparse.ArgumentParser(description='Standalone exact rational verifier for DTU Master Planning certificates.')
    ap.add_argument('certs', nargs='+', help='Certificate JSON or JSON.GZ file(s)')
    ap.add_argument('--instance-dir', required=True, help='Directory containing official raw DTU .txt instance files')
    ap.add_argument('--cT', default='1', help='Expected makespan weight C^T (default: 1)')
    ap.add_argument('--cO', default='100', help='Expected hatch-overstowage weight C^O (default: 100)')
    ap.add_argument('--rob-convention', choices=['port1_ov', 'literal_c3'], default='port1_ov',
                    help='Expected ROB overstowage convention (default: port1_ov)')
    ap.add_argument('--allow-continuous-x', action='store_true',
                    help='Allow continuous x in primal_28type certificates (default: strictly require integer x)')
    ap.add_argument('--require-distinct-count', type=int, default=None,
                    help='Require exactly N distinct official DTU instances across the verified batch')
    ap.add_argument('--check-summary-json', default=None,
                    help='Cross-check every verified exact rational bound against a published summary JSON')
    ap.add_argument('--root-cert-dir', default=None,
                    help='Directory of root_dual certificates to independently cross-check B&B root_ns_lb values')
    ap.add_argument('--workers', type=int, default=1, help='Parallel stdlib worker processes (default: 1)')
    args = ap.parse_args()

    exp_cT = _frac(args.cT)
    exp_cO = _frac(args.cO)
    req_int_x = not args.allow_continuous_x
    seen_instances = set()
    n_ok = 0

    summary_map = None
    summary_meta = None
    if args.check_summary_json is not None:
        with open(args.check_summary_json, 'r', encoding='utf-8') as sf:
            sdata = json.load(sf)
        summary_meta = {k: v for k, v in sdata.items() if k != 'results'}
        summary_map = {}
        for r in sdata.get('results', []):
            r_inst = r.get('instance')
            if not isinstance(r_inst, str) or not r_inst:
                print(f'FAILED summary JSON {args.check_summary_json}: missing instance key', file=sys.stderr)
                sys.exit(1)
            if r_inst in summary_map:
                print(f'FAILED summary JSON {args.check_summary_json}: duplicate instance {r_inst!r}', file=sys.stderr)
                sys.exit(1)
            summary_map[r_inst] = r

    tasks = [(cp, args.instance_dir, exp_cT, exp_cO, args.rob_convention, req_int_x) for cp in args.certs]
    try:
        if args.workers > 1 and len(tasks) > 1:
            with concurrent.futures.ProcessPoolExecutor(max_workers=args.workers) as ex:
                results_iter = list(ex.map(_verify_one_worker, tasks))
        else:
            results_iter = [_verify_one_worker(t) for t in tasks]
        for cp, res in results_iter:
            inst = res['instance']
            if inst in seen_instances:
                _fail(f'Duplicate instance {inst!r} in verified batch')
            seen_instances.add(inst)
            if summary_map is not None:
                if inst not in summary_map:
                    _fail(f'Instance {inst!r} missing from summary JSON {args.check_summary_json}')
                verified_root_res = None
                if res['certificate_type'] == 'bb_tree' and args.root_cert_dir is not None:
                    rcp = os.path.join(args.root_cert_dir, inst.replace('.txt', '_root_dual.json.gz'))
                    verified_root_res = verify_root_cert_for_instance(
                        rcp,
                        expected_instance=inst,
                        instance_dir=args.instance_dir,
                        expected_cT=exp_cT,
                        expected_cO=exp_cO,
                        expected_rob_convention=args.rob_convention,
                        require_integer_x=req_int_x,
                    )
                check_summary_record(
                    res,
                    summary_map[inst],
                    summary_meta=summary_meta,
                    expected_rob_convention=args.rob_convention,
                    expected_cT=exp_cT,
                    expected_cO=exp_cO,
                    verified_root_res=verified_root_res,
                    expected_summary_count=len(summary_map),
                )
            n_ok += 1
            if len(args.certs) <= 25:
                print(f'VERIFIED {os.path.basename(cp)}: {json.dumps(res)}')
        if summary_map is not None and len(seen_instances) != len(summary_map):
            _fail(
                f'Summary JSON {args.check_summary_json} has {len(summary_map)} rows, '
                f'but batch verified {len(seen_instances)} distinct instances'
            )
    except Exception as e:
        print(f'FAILED verification: {e}', file=sys.stderr)
        sys.exit(1)

    if args.require_distinct_count is not None and len(seen_instances) != args.require_distinct_count:
        print(
            f'FAILED batch count: verified {len(seen_instances)} distinct instances, expected {args.require_distinct_count}',
            file=sys.stderr,
        )
        sys.exit(1)

    extra = f', summary_match={os.path.basename(args.check_summary_json)}' if summary_map is not None else ''
    print(
        f'ALL {n_ok}/{len(args.certs)} DISTINCT CERTIFICATES VERIFIED EXACTLY '
        f'(cT={exp_cT}, cO={exp_cO}, rob_convention={args.rob_convention}, '
        f'require_integer_x={req_int_x}{extra}, 0 ERRORS).'
    )


if __name__ == '__main__':
    main()
